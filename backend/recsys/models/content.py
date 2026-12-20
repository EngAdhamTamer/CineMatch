"""Content-based recommender.

Each movie becomes a TF-IDF vector built from its genres, decade, title words,
MovieLens user tags and (when TMDB is enabled) overview, director, cast and
keywords. A user's taste profile is the rating-weighted sum of the vectors of
the movies they rated; candidates are scored by similarity to that profile.
Works from the very first rating and for brand-new movies (no ratings needed).
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


def rating_weights(r: np.ndarray) -> np.ndarray:
    """Liked (4-5) pushes the profile towards an item, disliked (1-2) away from it."""
    return r.astype(np.float32) - 2.5


class ContentModel:
    def __init__(self, max_features: int = 20000):
        self.vectorizer = TfidfVectorizer(max_features=max_features, min_df=2,
                                          sublinear_tf=True, stop_words="english",
                                          token_pattern=r"(?u)\b[\w'-]{2,}\b")

    def fit(self, docs: list[str]) -> "ContentModel":
        self.X = normalize(self.vectorizer.fit_transform(docs).astype(np.float32)).tocsr()
        return self

    def add_item(self, doc: str) -> None:
        row = normalize(self.vectorizer.transform([doc]).astype(np.float32))
        self.X = sp.vstack([self.X, row]).tocsr()

    def profile(self, rated: np.ndarray, ratings: np.ndarray):
        w = rating_weights(ratings)
        return self.X[rated].T @ w  # dense vector (n_features,)

    def score(self, rated: np.ndarray, ratings: np.ndarray) -> np.ndarray:
        if len(rated) == 0:
            return np.zeros(self.X.shape[0], dtype=np.float32)
        p = np.asarray(self.profile(rated, ratings)).ravel()
        norm = np.linalg.norm(p)
        if norm == 0:
            return np.zeros(self.X.shape[0], dtype=np.float32)
        return np.asarray(self.X @ (p / norm)).ravel()

    def sims(self, items: np.ndarray, others: np.ndarray) -> np.ndarray:
        return (self.X[items] @ self.X[others].T).toarray()

    def similar(self, item: int, n: int = 12) -> tuple[np.ndarray, np.ndarray]:
        s = (self.X @ self.X[item].T).toarray().ravel()
        s[item] = -1
        top = np.argpartition(-s, n)[:n]
        top = top[np.argsort(-s[top])]
        return top, s[top]

    def predict(self, rated: np.ndarray, ratings: np.ndarray, targets: np.ndarray, k: int = 30) -> np.ndarray:
        """Rating prediction via content-kNN (used for RMSE/MAE)."""
        mu = ratings.mean()
        S = self.sims(targets, rated)
        out = np.full(len(targets), mu, dtype=np.float64)
        dev = ratings - mu
        for t in range(len(targets)):
            s = S[t]
            if len(s) > k:
                keep = np.argpartition(-s, k)[:k]
            else:
                keep = np.arange(len(s))
            s_k = np.clip(s[keep], 0, None)
            if s_k.sum() > 1e-6:
                out[t] = mu + (s_k @ dev[keep]) / s_k.sum()
        return np.clip(out, 1, 5)

    def explain(self, cands: np.ndarray, rated: np.ndarray, ratings: np.ndarray) -> np.ndarray:
        """For each candidate, the index (into `rated`) of the liked movie it most resembles."""
        S = self.sims(cands, rated) * np.clip(rating_weights(ratings), 0, None)[None, :]
        return S.argmax(axis=1), S.max(axis=1)
