"""Offline evaluation + hybrid weight tuning on MovieLens 1M.

Protocol
--------
* Per-user random 80/20 split of every user's ratings (seed 42).
* All five models are trained on the 80% part only.
* Rating prediction (RMSE / MAE) on every held-out rating.
* Top-N ranking (Precision@10, Recall@10, NDCG@10, catalogue coverage):
  relevant = held-out movies the user rated >= 4; candidates = every movie the
  user has not rated in the training part. Three scenarios:
    hot  - the model sees all of the user's training ratings
    warm - it sees only the user's 5 earliest ratings (new-ish user)
    cold - it sees no ratings, only demographics + favourite genres
  Favourite genres = the user's 3 most-liked genres in the training part (a stand-in for
  what a real user ticks at sign-up).
* Hybrid weights for each stage are grid-searched (step 0.1) on 500 "tuning"
  users, and all reported numbers come from 1,500 different "test" users.
"""
from __future__ import annotations

import itertools
import logging
import time

import numpy as np
import pandas as pd

from .constants import APPROACHES, APPROACH_LABELS, GENRES, HOT_MIN
from .engine import CineMatchEngine
from .hybrid import DEFAULT_WEIGHTS, ITEM_COLD_FACTOR, ITEM_COLD_WEIGHTS, zscore
from .metrics import mae, ranking_metrics, rmse, top_k

log = logging.getLogger(__name__)
K = 10
WARM_N = 5


def split_per_user(ratings: pd.DataFrame, test_frac: float = 0.2, seed: int = 42):
    r = ratings.sample(frac=1.0, random_state=seed)
    pos = r.groupby("user_id").cumcount()
    n = r.groupby("user_id")["movie_id"].transform("size")
    is_test = pos < (n * test_frac).round()
    return r[~is_test].copy(), r[is_test].copy()


def favourite_genres(train: pd.DataFrame, movies: pd.DataFrame, top: int = 3) -> dict[int, list[str]]:
    liked = train[train["rating"] >= 4].merge(movies[["movie_id", "genres"]], on="movie_id")
    liked = liked.assign(genre=liked["genres"].str.split("|")).explode("genre")
    counts = liked.groupby(["user_id", "genre"]).size().reset_index(name="n")
    counts = counts.sort_values(["user_id", "n"], ascending=[True, False])
    return counts.groupby("user_id")["genre"].apply(lambda s: list(s[:top])).to_dict()


def weight_grid(components: list[str], step: int = 10):
    for combo in itertools.product(range(step + 1), repeat=len(components)):
        if sum(combo) == step:
            yield {c: v / step for c, v in zip(components, combo)}


class _UserCase:
    __slots__ = ("profile", "rated", "ratings", "cand", "rel")


def _cases(eng, user_ids, scenario, train_by_user, test_by_user, profiles):
    out = []
    for uid in user_ids:
        tr = train_by_user[uid]
        te = test_by_user[uid]
        c = _UserCase()
        c.profile = profiles[uid]
        if scenario == "hot":
            sub = tr
        elif scenario == "warm":
            sub = tr.nsmallest(WARM_N, "timestamp")
        else:
            sub = tr.iloc[:0]
        c.rated = sub["movie_id"].map(eng.id2idx).to_numpy(int)
        c.ratings = sub["rating"].to_numpy(np.float32)
        c.cand = np.ones(eng.n_items, dtype=bool)
        c.cand[tr["movie_id"].map(eng.id2idx).to_numpy(int)] = False
        c.rel = np.zeros(eng.n_items, dtype=bool)
        c.rel[te.loc[te["rating"] >= 4, "movie_id"].map(eng.id2idx).to_numpy(int)] = True
        out.append(c)
    return out


def _z_tensor(eng, cases, comps, avail):
    Z = np.zeros((len(cases), len(comps), eng.n_items), dtype=np.float32)
    for u, c in enumerate(cases):
        s = eng.component_scores(c.profile, c.rated, c.ratings, components=comps)
        for j, name in enumerate(comps):
            if name in s:
                Z[u, j] = zscore(s[name], avail[name] & c.cand)
    return Z


def _hybrid_scores(Z, A, w_vec, cand, comps):
    num = np.einsum("uci,c->ui", Z, w_vec)
    den = (A * w_vec[:, None]).sum(0)
    # same item cold-start switch as hybrid.combine: unscored items -> content + knowledge
    factor = 0.5 + 0.5 * den / max(float(w_vec.sum()), 1e-9)
    # same item cold-start switch as hybrid.combine (no new movies offline, so only unscored items)
    cold_w = np.array([ITEM_COLD_WEIGHTS.get(c, 0.0) for c in comps], dtype=np.float32)
    orphan = den == 0
    if orphan.any() and cold_w.sum() > 0:
        num[:, orphan] = np.einsum("uci,c->ui", Z[:, :, orphan], cold_w)
        den[orphan] = (A[:, orphan] * cold_w[:, None]).sum(0)
        factor[orphan] = ITEM_COLD_FACTOR
    s = np.where(den[None, :] > 0, num / np.maximum(den[None, :], 1e-9) * factor[None, :], -np.inf)
    s[~cand] = -np.inf
    return s


def evaluate(movies, users, ratings, tags=None, tmdb=None, n_tune=500, n_test=1500, seed=42) -> dict:
    t0 = time.time()
    train, test = split_per_user(ratings, seed=seed)
    log.info("Split: %d train / %d test ratings", len(train), len(test))
    eng = CineMatchEngine.build(movies, users, train, tags, tmdb)
    favs = favourite_genres(train, movies)
    uinfo = users.set_index("user_id")
    profiles = {int(u): {"gender": r.gender, "age": int(r.age), "occupation": int(r.occupation),
                         "favorite_genres": favs.get(int(u), [])} for u, r in uinfo.iterrows()}
    train_by_user = {u: g for u, g in train.groupby("user_id")}
    test_by_user = {u: g for u, g in test.groupby("user_id")}
    avail = eng.availability()

    eligible = sorted(test.loc[test["rating"] >= 4, "user_id"].unique())
    rng = np.random.default_rng(seed)
    rng.shuffle(eligible)
    tune_users = eligible[:n_tune]
    test_users = eligible[n_tune:n_tune + n_test]

    stage_comps = {"cold": ["demographic", "knowledge"], "warm": APPROACHES, "hot": APPROACHES}
    weights, ranking = {}, {}
    for scenario, comps in stage_comps.items():
        log.info("Ranking scenario '%s'...", scenario)
        A = np.stack([avail[c] for c in comps]).astype(np.float32)

        # ---- tune weights on the tuning users
        tcases = _cases(eng, tune_users, scenario, train_by_user, test_by_user, profiles)
        Z = _z_tensor(eng, tcases, comps, avail)
        cand = np.stack([c.cand for c in tcases])
        rel = np.stack([c.rel for c in tcases])
        best, best_ndcg = None, -1.0
        for w in weight_grid(comps):
            w_vec = np.array([w[c] for c in comps], dtype=np.float32)
            _, _, nd = ranking_metrics(top_k(_hybrid_scores(Z, A, w_vec, cand, comps), K), rel, K)
            if nd.mean() > best_ndcg:
                best, best_ndcg = w, float(nd.mean())
        weights[scenario] = {c: round(best.get(c, 0.0), 2) for c in APPROACHES}
        log.info("  best %s weights %s (tuning NDCG@10 %.4f)", scenario, weights[scenario], best_ndcg)
        del Z

        # ---- report on the test users
        cases = _cases(eng, test_users, scenario, train_by_user, test_by_user, profiles)
        Z = _z_tensor(eng, cases, comps, avail)
        cand = np.stack([c.cand for c in cases])
        rel = np.stack([c.rel for c in cases])
        rows = []

        def report(name, scores):
            top = top_k(scores, K)
            p, r, nd = ranking_metrics(top, rel, K)
            rows.append({"model": name, "precision@10": round(float(p.mean()), 4),
                         "recall@10": round(float(r.mean()), 4), "ndcg@10": round(float(nd.mean()), 4),
                         "coverage": round(len(np.unique(top)) / eng.n_items, 4)})

        pop = np.where(cand, np.log1p(eng.counts)[None, :], -np.inf)
        report("Popularity (baseline)", pop)
        for j, c in enumerate(comps):
            s = np.where(cand & avail[c][None, :], Z[:, j], -np.inf)
            if scenario != "cold" or c in ("demographic", "knowledge"):
                report(APPROACH_LABELS[c], s)
        dw = np.array([DEFAULT_WEIGHTS[scenario][c] for c in comps], dtype=np.float32)
        report("Hybrid (hand-set weights)", _hybrid_scores(Z, A, dw, cand, comps))
        tw = np.array([weights[scenario][c] for c in comps], dtype=np.float32)
        report("Hybrid (tuned weights)", _hybrid_scores(Z, A, tw, cand, comps))
        ranking[scenario] = rows
        del Z

    # ---- rating prediction on every held-out rating
    log.info("Rating prediction (RMSE/MAE)...")
    preds = {k: [] for k in ["baseline", "demographic", "content", "cf", "mf"]}
    truth = []
    for uid, te in test_by_user.items():
        tr = train_by_user[uid]
        rated = tr["movie_id"].map(eng.id2idx).to_numpy(int)
        rr = tr["rating"].to_numpy(np.float32)
        tgt = te["movie_id"].map(eng.id2idx).to_numpy(int)
        pr = profiles[int(uid)]
        umean = rr.mean()
        base = np.clip(umean + (eng.quality[tgt] - eng.global_mean), 1, 5)
        preds["baseline"].append(base)
        preds["demographic"].append(eng.demo.predict(pr["gender"], pr["age"], pr["occupation"])[tgt])
        preds["content"].append(eng.content.predict(rated, rr, tgt))
        preds["cf"].append(eng.cf.predict(rated, rr, tgt, fallback=base))
        p, b = eng.mf.fold_in(rated, rr)
        preds["mf"].append(np.clip(eng.mf.predict_all(p, b)[tgt], 1, 5))
        truth.append(te["rating"].to_numpy(np.float32))
    truth = np.concatenate(truth)
    preds = {k: np.concatenate(v) for k, v in preds.items()}
    hw = {c: weights["hot"][c] for c in ["demographic", "content", "cf", "mf"]}
    tot = sum(hw.values()) or 1.0
    preds["hybrid"] = sum(hw[c] / tot * preds[c] for c in hw)
    names = {"baseline": "User mean + item bias (baseline)", "demographic": "Demographic",
             "content": "Content-based (content-kNN)", "cf": "Collaborative filtering (item-kNN)",
             "mf": "Matrix factorization (explicit biased ALS)", "hybrid": "Hybrid (weighted)"}
    rating_rows = [{"model": names[k], "rmse": round(rmse(v, truth), 4), "mae": round(mae(v, truth), 4)}
                   for k, v in preds.items()]

    n_u, n_i = users["user_id"].nunique(), movies["movie_id"].nunique()
    result = {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "runtime_seconds": round(time.time() - t0, 1),
        "dataset": {"name": "MovieLens 1M", "users": int(n_u), "movies": int(n_i), "ratings": int(len(ratings)),
                    "sparsity": round(1 - len(ratings) / (n_u * n_i), 4),
                    "rating_distribution": {str(k): int(v) for k, v in
                                            ratings["rating"].value_counts().sort_index().items()},
                    "genres": GENRES},
        "protocol": {"split": "per-user random 80/20, seed 42", "k": K, "relevant": "held-out rating >= 4",
                     "tuning_users": len(tune_users), "test_users": len(test_users),
                     "warm_ratings": WARM_N, "hot_threshold": HOT_MIN,
                     "train_ratings": int(len(train)), "test_ratings": int(len(test))},
        "rating_prediction": rating_rows,
        "ranking": ranking,
        "weights": weights,
    }
    log.info("Evaluation done in %.0fs", time.time() - t0)
    return result
