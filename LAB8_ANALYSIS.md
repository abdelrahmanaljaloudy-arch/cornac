# Lab #8 — AI Output Quality Investigation

## 1. Team and evaluation goal

| Field | Details |
|---|---|
| Team / student(s) and GitHub handle(s) | Individual — Abdelrahman Aljaloudy — [@abdelrahmanaljaloudy-arch](https://github.com/abdelrahmanaljaloudy-arch) |
| Fork / `semester-investigation` branch | https://github.com/abdelrahmanaljaloudy-arch/cornac/tree/semester-investigation (Lab #8 work on `lab8-abdelrahman`, merged by PR) |
| Evaluated system, source component link | Cornac 3.1.0 top-N recommendation. Models: [`MostPop`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/cornac/models/most_pop/recom_most_pop.py) (the model used in Lab #7) and [`BPR`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/cornac/models/bpr/recom_bpr.pyx) (Cython, compiled from the fork). Evaluation: the fork's [`RatioSplit`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/cornac/eval_methods/ratio_split.py) and [`ranking_eval`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/cornac/eval_methods/base_method.py#L108-L226) |
| Source revision (commit SHA) | [`78c6efc39fc0f492a5c367a0e5849789b199a5fd`](https://github.com/abdelrahmanaljaloudy-arch/cornac/commit/78c6efc39fc0f492a5c367a0e5849789b199a5fd) (Cornac `v3.1.0` + Lab #6/#7 changes + Lab #8 evaluation; no change to model code) |
| Stakeholder concern | Maya, AI Quality Lead: the Lab #7 checks are green, but do the recommended movies actually match what users like? Cornac's purpose is to recommend items a user will value; a list of irrelevant or always-the-same popular movies would pass functional tests and still fail users. She also wants to know whether the personalised model (BPR) is really better than the simple popularity list. |
| GQM goal | Analyze **the top-10 movie recommendations produced by Cornac's MostPop and BPR models** for the purpose of **evaluation and comparison**, with respect to **ranking relevance (and, complementarily, catalogue coverage)**, from the viewpoint of **Maya, the AI Quality Lead**, in the context of **my Cornac fork built from source on a GitHub-hosted Ubuntu CPU runner, evaluated offline on held-out MovieLens 100K ratings**. |

| ID | Focused question | Metric(s) and why appropriate |
|---|---|---|
| **Q1** | How well do Cornac's top-10 lists retrieve movies that users really liked in held-out data? | **NDCG@10** (primary): rewards relevant movies and rewards them more near the top, like a user reading a list from the top; 0 = no relevant movie in the top 10, 1 = perfect order. **Recall@10**: share of each user's liked held-out movies that appear in the top 10; higher = fewer missed movies. Both are averaged over users. |
| **Q2** | Does the personalised BPR model (Cornac README settings) recommend better than the non-personalised MostPop baseline on the same held-out ratings, and does it recommend a wider part of the catalogue? | Same NDCG@10/Recall@10 per model on identical splits, repeated over 3 seeds; **paired per-user NDCG@10 comparison** (BPR better / MostPop better / tie); **catalogue coverage@10** (distinct recommended movies ÷ training movies; higher = less popularity concentration). |

## 2. Evaluation data and procedure

| Item | Your investigation |
|---|---|
| Dataset and official source link | **MovieLens 100K** (GroupLens, University of Minnesota, 1998): https://grouplens.org/datasets/movielens/100k/. Downloaded at run time by Cornac's own loader `cornac.datasets.movielens.load_feedback(variant="100K")` from `files.grouplens.org`; **not committed** to the fork (the licence does not allow redistribution). Fingerprint of the loaded ratings (SHA-256 of sorted user/item/rating lines): `d401f30e…f94ecbb2`. |
| Reference outcome / ground truth and its limitations | Real explicit ratings (1–5 stars) given by real users. **Relevant** = a held-out (test) rating **≥ 4**. Limitations: a movie the user never rated is counted as not relevant, although the user might like it (unobserved ≠ negative); ratings come from 1997–98 web users and are biased towards popular movies, which favours a popularity model; a 1–3 star test rating is treated as not relevant. |
| Size evaluated (users/items, ratings, queries or images) | 100,000 ratings, 943 users, 1,682 movies. Per split: 80,000 training ratings; 19,971 / 19,958 / 19,968 test ratings (seeds 123 / 456 / 789; test ratings of movies absent from training are excluded); **918 / 920 / 918 evaluated users** (users with ≥ 1 relevant test movie); 1,656 / 1,645 / 1,653 candidate movies. |
| Train/validation/test split or held-out selection; leakage safeguards | Cornac `RatioSplit`: random 80 % train / 20 % test, `exclude_unknowns=True`, repeated with seeds **123** (seed of Cornac's README experiment), **456**, **789**. Models are fitted on the training part only. A user's own training positives are removed from that user's candidate list, so the model cannot score points by re-recommending already-known liked movies. Both models use **the same split object** for each seed. No hyper-parameter was tuned on the test data (BPR uses the README values). |
| Model/weights, software version, metric settings (e.g., K, thresholds, label mapping) | Cornac 3.1.0 compiled from the fork. **MostPop** (no parameters; score = number of training ratings of the movie). **BPR**: `k=10` factors, `max_iter=200`, `learning_rate=0.001`, `lambda_reg=0.01`, `seed=` split seed (Cornac README configuration). Metrics: Cornac `Recall(k=10)`, `NDCG(k=10)` (binary gain, log2 discount), rating threshold 4.0. Recall@10 per user = relevant movies in top 10 ÷ all relevant test movies of the user; NDCG@10 = DCG@10 ÷ ideal DCG@10; both averaged over evaluated users (denominator = 918/920/918). Coverage@10 = distinct movies in all top-10 lists ÷ training movies. **Self-check:** the script recomputes Recall@10 and NDCG@10 per user with its own code from the same top-10 lists and stops with an error if any value differs from Cornac's. |
| Baseline and comparison configuration (or justified alternative analysis) | **Baseline:** MostPop — the model executed in Lab #7, the simplest reasonable recommender. **Comparison:** BPR — Cornac's personalised pairwise-ranking matrix factorisation with the settings Cornac documents. Same data, splits, candidates, K and threshold. **Validity risk:** offline random-split evaluation with "unrated = not relevant" can favour popularity-based recommendations, because popular movies are also the ones most likely to have a held-out rating. |

## 3. GitHub execution and measured results

**Evaluation script/source URL:** [`lab8/evaluate_recommenders.py`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/lab8/evaluate_recommenders.py) · workflow [`.github/workflows/lab8-evaluate.yml`](https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/78c6efc39fc0f492a5c367a0e5849789b199a5fd/.github/workflows/lab8-evaluate.yml)  
**GitHub Actions run URL(s):** https://github.com/abdelrahmanaljaloudy-arch/cornac/actions/runs/47111480167/job/144271087988 (✅ 5 min 14 s; building Cornac 4 min 36 s; evaluation 7 s)  
**Runner / runtime / relevant versions:** GitHub-hosted `ubuntu-24.04`, CPU only; Python 3.12.16; NumPy 2.5.5; Cornac 3.1.0 installed with `pip install -e .` from the checkout and loaded from `/home/runner/work/cornac/cornac/cornac` (printed by the job); commit `78c6efc` printed as `GITHUB_SHA`.  
**Result artifact or report URL (if available):** artifact `lab8-report` (`lab8-report.json`) on the run page above; the essential numbers are copied below because artifacts expire.

Per split (same users and candidates for both models):

| Seed | Model | Users | Recall@10 | NDCG@10 | Coverage@10 (distinct movies) | Users with ≥ 1 hit | Per-user NDCG@10: BPR better / MostPop better / tie |
|---:|---|---:|---:|---:|---:|---:|---|
| 123 | MostPop | 918 | 0.1208 | 0.1445 | 0.0223 (37) | 575 | 253 / 171 / 494 |
| 123 | BPR | 918 | 0.1195 | **0.1500** | 0.0242 (40) | 577 | |
| 456 | MostPop | 920 | **0.1235** | **0.1457** | 0.0231 (38) | 570 | 267 / 192 / 461 |
| 456 | BPR | 920 | 0.1155 | 0.1447 | 0.0267 (44) | 552 | |
| 789 | MostPop | 918 | 0.1200 | 0.1430 | 0.0242 (40) | 561 | 292 / 202 / 424 |
| 789 | BPR | 918 | 0.1144 | **0.1494** | 0.0242 (40) | 560 | |

Summary over the three seeds:

| Evaluation | Cases evaluated | Primary metric (name, value, units) | Complementary metric / observation |
|---|---:|---|---|
| Baseline — MostPop | 918–920 users × 3 splits | NDCG@10 mean **0.1444** (min 0.1430, max 0.1457) | Recall@10 mean **0.1214** (0.1200–0.1235); coverage@10 mean 0.0232 (37–40 of ~1,650 movies) |
| Comparison — BPR (README settings) | same users and splits | NDCG@10 mean **0.1480** (min 0.1447, max 0.1500) — **+0.0036 (+2.5 %)**, higher in 2 of 3 seeds | Recall@10 mean **0.1165** (0.1144–0.1195) — **−0.0049 (−4.1 %)**, lower in all 3 seeds; coverage@10 mean 0.0250 (40–44 movies) |

Checks on the evaluation itself: the script's own Recall/NDCG equalled Cornac's per-user values in every run (max difference 2.2 × 10⁻¹⁶). BPR with seed 123 gives **Recall@10 = 0.1195 and NDCG@10 = 0.1500, exactly the values in Cornac's README**, so the fork, the split and the metrics reproduce the documented experiment.

**One meaningful difference or observed failure:** The two metrics disagree. BPR ranks liked movies slightly higher (better NDCG@10 in 2/3 splits) and wins for more individual users in every split (253 vs 171, 267 vs 192, 292 vs 202 users; a sign test on the non-tied users gives p < 0.001 in each split), but it finds fewer of the liked movies overall (lower Recall@10 in 3/3 splits). For about half of the users (424–494) both models score exactly the same, mostly because neither puts a liked movie in the top 10. The most important observation is coverage: across ~920 users, **MostPop recommends only 37–40 distinct movies and BPR only 40–44** out of ~1,650, i.e. with the README settings the "personalised" model still behaves almost like a popularity list.

## 4. Interpretation and engineering decision

**Answer to Q1 (supported by your numbers):** Recommendation quality is modest but clearly above "no signal": both models reach NDCG@10 ≈ 0.14–0.15 and Recall@10 ≈ 0.12, i.e. on average about 12 % of a user's liked held-out movies appear in their top 10, and about 61–63 % of users (552–577 of ~918) get at least one liked movie in their list. For the other ~37–39 % of users the top 10 contains nothing they rated ≥ 4. The numbers are stable across the three splits (range ≤ 0.008), so they are not the result of one lucky split.

**Answer to Q2 (supported by your comparison or alternative evidence):** BPR is **not clearly better** than MostPop under this setting. It improves NDCG@10 by only 0.0036 on average and not in every split (seed 456: −0.0010), it lowers Recall@10 in every split (−0.0049 on average), and its catalogue coverage is only slightly wider (40–44 vs 37–40 movies). It does help more individual users than it hurts (≈ 58–60 % of the non-tied users), but the gains are small. So the personalised model does not deliver a meaningful quality improvement over the popularity baseline with its documented configuration, and both models concentrate on a very small set of popular movies.

**Main limitation / validity concern:** The ground truth only contains movies users chose to rate. Unrated movies are counted as "not relevant", and popular movies are the most likely to be rated, so this offline protocol rewards popularity and may underestimate a model that recommends less-known movies the user would like. In addition: one small, old dataset; random (not time-based) splits; only three seeds; BPR evaluated only with the README hyper-parameters (not tuned). The conclusion is therefore "no meaningful difference **in this offline setting**", not "BPR cannot be better".

**Engineering decision and next useful investigation:** Do **not** switch the feature to BPR (README settings) on the basis of these results — the higher NDCG is too small and inconsistent and comes with lower recall; **keep MostPop as the baseline** that any candidate must beat, and do not claim the current output is personalised. Next: (1) tune BPR on a separate validation split (e.g. learning rate 0.01–0.05, more iterations, more factors) and re-run the same workflow; (2) keep coverage (and a long-tail/novelty measure) as a release criterion next to NDCG, because both models recommend only ~2.5 % of the catalogue; (3) use a time-based split to better match real use.

## 5. Final GitHub evidence and contributions

| Item | Link / contribution |
|---|---|
| Final `LAB8_ANALYSIS.md` URL | https://github.com/abdelrahmanaljaloudy-arch/cornac/blob/semester-investigation/LAB8_ANALYSIS.md |
| Pull request URL | [#2 — lab8-abdelrahman → semester-investigation](https://github.com/abdelrahmanaljaloudy-arch/cornac/pull/2) (merged with a merge commit, not squash) |
| Merged-commit URL | [`ace023d9fb99b93a82b697f2766b47e41c2a1140`](https://github.com/abdelrahmanaljaloudy-arch/cornac/commit/ace023d9fb99b93a82b697f2766b47e41c2a1140) (parents `d29abad` and `d907ea0`) |
| Student 1 — meaningful contribution and commit link(s) | Abdelrahman Aljaloudy: evaluation script, CI workflow and protocol — [`78c6efc`](https://github.com/abdelrahmanaljaloudy-arch/cornac/commit/78c6efc39fc0f492a5c367a0e5849789b199a5fd); analysis record — [`d907ea0`](https://github.com/abdelrahmanaljaloudy-arch/cornac/commit/d907ea0176dce5add804d9babbc420b28a160638) |
| Student 2 — meaningful contribution and commit link(s), if applicable | Not applicable (individual) |
| LLM assistance used (if any), and how its output was checked | Claude (Anthropic) helped write the evaluation script, the workflow and this record. Checked by: reading the fork's `RatioSplit`, `ranking_eval`, `Recall` and `NDCG` code to confirm the candidate rule, threshold and formulas; an independent re-computation of Recall@10/NDCG@10 inside the script that must match Cornac's per-user values (max difference 2.2 × 10⁻¹⁶); reproducing the README's BPR numbers exactly (0.1195 / 0.1500, seed 123); and copying every number in this file from the GitHub Actions log of run 47111480167. |
