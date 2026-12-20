"""Demographic recommender.

Users are grouped into segments by (gender, age group, occupation). For each segment
we estimate how much it likes every movie with hierarchical Bayesian shrinkage:

    global -> (age) -> (gender, age) -> (gender, age, occupation)

est_level = (sum_level + m * est_parent) / (count_level + m)

so small segments fall back smoothly on their parent segment. Used for users
with no rating history (cold start) and as a light signal for everyone.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..constants import AGE_CODES, OCC_CODES

GENDER_CODES = ["M", "F"]


class DemographicModel:
    def __init__(self, shrink: float = 10.0, pop_weight: float = 0.35):
        self.m = shrink
        self.pop_weight = pop_weight

    # ---- segment index helpers -------------------------------------------------
    @staticmethod
    def _gi(g):
        return GENDER_CODES.index(g) if g in GENDER_CODES else 0

    @staticmethod
    def _ai(a):
        return AGE_CODES.index(int(a)) if a is not None and int(a) in AGE_CODES else 2

    @staticmethod
    def _oi(o):
        return OCC_CODES.index(int(o)) if o is not None and int(o) in OCC_CODES else 0

    # ---- training ---------------------------------------------------------------
    def fit(self, ratings: pd.DataFrame, users: pd.DataFrame, n_items: int) -> "DemographicModel":
        """ratings: columns user_idx, item_idx, rating. users: user_idx, gender, age, occupation."""
        u = users.set_index("user_idx")
        df = ratings.join(u[["gender", "age", "occupation"]], on="user_idx")
        gi = df["gender"].map(self._gi).to_numpy()
        ai = df["age"].map(self._ai).to_numpy()
        oi = df["occupation"].map(self._oi).to_numpy()
        item = df["item_idx"].to_numpy()
        r = df["rating"].to_numpy(dtype=np.float64)
        nA, nO = len(AGE_CODES), len(OCC_CODES)
        m = self.m

        def agg(seg, n_seg):
            s = np.zeros((n_seg, n_items))
            c = np.zeros((n_seg, n_items))
            np.add.at(s, (seg, item), r)
            np.add.at(c, (seg, item), 1)
            return s, c

        mu = r.mean()
        s0 = np.bincount(item, weights=r, minlength=n_items)
        c0 = np.bincount(item, minlength=n_items).astype(float)
        est0 = (s0 + m * mu) / (c0 + m)

        s1, c1 = agg(ai, nA)
        est1 = (s1 + m * est0) / (c1 + m)

        seg2 = gi * nA + ai
        s2, c2 = agg(seg2, 2 * nA)
        est2 = (s2 + m * est1[np.arange(2 * nA) % nA]) / (c2 + m)

        seg3 = seg2 * nO + oi
        s3, c3 = agg(seg3, 2 * nA * nO)
        est3 = (s3 + m * est2[np.arange(2 * nA * nO) // nO]) / (c3 + m)

        self.mu = mu
        self.est = est3.astype(np.float32)                    # predicted rating per segment
        # popularity of each item inside the (gender, age) segment, log-scaled 0..1
        pop2 = np.log1p(c2)
        self.pop = (pop2 / np.maximum(pop2.max(axis=1, keepdims=True), 1e-9)).astype(np.float32)
        self.count3 = c3.astype(np.float32)
        self.n_items = n_items
        return self

    def segment(self, gender, age, occupation) -> tuple[int, int]:
        seg2 = self._gi(gender) * len(AGE_CODES) + self._ai(age)
        return seg2 * len(OCC_CODES) + self._oi(occupation), seg2

    # ---- inference -------------------------------------------------------------
    def predict(self, gender, age, occupation) -> np.ndarray:
        """Predicted rating (1-5) for every item for this demographic profile."""
        s3, _ = self.segment(gender, age, occupation)
        return self.est[s3]

    def score(self, gender, age, occupation) -> np.ndarray:
        """Ranking score: liked by the segment AND popular in it."""
        s3, s2 = self.segment(gender, age, occupation)
        quality = (self.est[s3] - 1.0) / 4.0
        return (1 - self.pop_weight) * quality + self.pop_weight * self.pop[s2]

    def add_item(self) -> None:
        """New catalogue item: no demographic evidence yet -> use global mean / zero popularity."""
        self.est = np.hstack([self.est, np.full((self.est.shape[0], 1), self.mu, np.float32)])
        self.pop = np.hstack([self.pop, np.zeros((self.pop.shape[0], 1), np.float32)])
        self.count3 = np.hstack([self.count3, np.zeros((self.count3.shape[0], 1), np.float32)])
        self.n_items += 1
