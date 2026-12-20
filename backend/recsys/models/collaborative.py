"""Item-based collaborative filtering (item-kNN).

Item-item similarity = adjusted cosine on user-mean-centred ratings, shrunk by
the number of co-raters (sim * n / (n + shrink)) and pruned to the top-K
neighbours per item. Because similarities are item-item, any user (even one who
registered a minute ago) gets CF recommendations from their ratings instantly,
without retraining.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp


class ItemKNN:
    def __init__(self, k: int = 50, shrink: float = 25.0):
        self.k = k
        self.shrink = shrink

    def fit(self, user_idx: np.ndarray, item_idx: np.ndarray, rating: np.ndarray,
            n_users: int, n_items: int) -> "ItemKNN":
        r = rating.astype(np.float32)
        umean = np.bincount(user_idx, weights=r, minlength=n_users) / np.maximum(
            np.bincount(user_idx, minlength=n_users), 1)
        centred = r - umean[user_idx]
        R = sp.csr_matrix((centred, (user_idx, item_idx)), shape=(n_users, n_items), dtype=np.float32)
        B = sp.csr_matrix((np.ones_like(r), (user_idx, item_idx)), shape=(n_users, n_items), dtype=np.float32)

        num = (R.T @ R).toarray()
        sq = np.sqrt(np.maximum(np.diag(num), 1e-9))
        sim = num / sq[:, None] / sq[None, :]
        co = (B.T @ B).toarray()
        sim *= co / (co + self.shrink)
        np.fill_diagonal(sim, 0)
        sim[sim < 0] = 0  # keep positive neighbours only

        # prune to top-K per row
        k = min(self.k, n_items - 1)
        top = np.argpartition(-sim, k, axis=1)[:, :k]
        rows = np.repeat(np.arange(n_items), k)
        vals = sim[np.arange(n_items)[:, None], top].ravel()
        S = sp.csr_matrix((vals, (rows, top.ravel())), shape=(n_items, n_items), dtype=np.float32)
        S.eliminate_zeros()
        self.S = S
        return self

    def add_item(self) -> None:
        n = self.S.shape[0] + 1
        self.S = sp.csr_matrix((self.S.data, self.S.indices, np.append(self.S.indptr, self.S.indptr[-1])),
                               shape=(n, n))

    # ---- inference -------------------------------------------------------------
    def score(self, rated: np.ndarray, ratings: np.ndarray) -> np.ndarray:
        """Top-N score: sum of similarities to the user's rated items, weighted by
        how much they liked them (rating - 2.5)."""
        n = self.S.shape[0]
        if len(rated) == 0:
            return np.zeros(n, dtype=np.float32)
        w = np.zeros(n, dtype=np.float32)
        w[rated] = ratings.astype(np.float32) - 2.5
        return np.asarray(self.S @ w).ravel()

    def predict(self, rated: np.ndarray, ratings: np.ndarray, targets: np.ndarray,
                fallback: np.ndarray | None = None) -> np.ndarray:
        """Classic item-kNN rating prediction: mean + weighted neighbour deviations."""
        mu = ratings.mean()
        sub = self.S[targets][:, rated].toarray()
        dev = ratings - mu
        den = sub.sum(axis=1)
        out = np.where(den > 1e-6, mu + (sub @ dev) / np.maximum(den, 1e-6),
                       fallback if fallback is not None else mu)
        return np.clip(out, 1, 5)

    def neighbours(self, item: int, n: int = 12) -> tuple[np.ndarray, np.ndarray]:
        row = self.S[item]
        order = np.argsort(-row.data)[:n]
        return row.indices[order], row.data[order]

    def explain(self, cands: np.ndarray, rated: np.ndarray, ratings: np.ndarray):
        sub = self.S[cands][:, rated].toarray() * np.clip(ratings - 2.5, 0, None)[None, :]
        return sub.argmax(axis=1), sub.max(axis=1)
