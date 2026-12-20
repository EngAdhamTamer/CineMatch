"""Matrix factorization with biases, trained by Alternating Least Squares (ALS-WR).

    r_ui ~ mu + b_u + b_i + p_u . q_i

Each half-step solves a small ridge regression per user (items fixed) or per
item (users fixed), with weighted-lambda regularisation (lambda * n_ratings).
A new user is "folded in" with a single user step on their own ratings, so
web-app users get MF recommendations without retraining the whole model.
"""
from __future__ import annotations

import logging

import numpy as np
import scipy.sparse as sp

log = logging.getLogger(__name__)


def _solve_rows(M: sp.csr_matrix, target_of, F: np.ndarray, lam: float) -> np.ndarray:
    """For every row r of M: solve min ||y - [F_j,1] w||^2 + lam*n*||w||^2 over its nonzeros."""
    n_rows = M.shape[0]
    d = F.shape[1] + 1
    Fa = np.hstack([F, np.ones((F.shape[0], 1), dtype=F.dtype)])
    out = np.zeros((n_rows, d), dtype=np.float64)
    eye = np.eye(d)
    for r in range(n_rows):
        s, e = M.indptr[r], M.indptr[r + 1]
        if s == e:
            continue
        cols = M.indices[s:e]
        y = target_of(r, cols, M.data[s:e])
        X = Fa[cols]
        A = X.T @ X + lam * (e - s) * eye
        out[r] = np.linalg.solve(A, X.T @ y)
    return out


class ALSMF:
    def __init__(self, factors: int = 48, reg: float = 0.05, iterations: int = 15, seed: int = 42):
        self.k = factors
        self.reg = reg
        self.iters = iterations
        self.seed = seed

    def fit(self, user_idx, item_idx, rating, n_users, n_items) -> "ALSMF":
        r = rating.astype(np.float64)
        R = sp.csr_matrix((r, (user_idx, item_idx)), shape=(n_users, n_items))
        Rt = R.T.tocsr()
        rng = np.random.default_rng(self.seed)
        self.mu = r.mean()
        P = rng.normal(0, 0.1, (n_users, self.k))
        Q = rng.normal(0, 0.1, (n_items, self.k))
        bu = np.zeros(n_users)
        bi = np.zeros(n_items)
        for it in range(self.iters):
            W = _solve_rows(R, lambda u, cols, y: y - self.mu - bi[cols], Q, self.reg)
            P, bu = W[:, :-1], W[:, -1]
            W = _solve_rows(Rt, lambda i, rows, y: y - self.mu - bu[rows], P, self.reg)
            Q, bi = W[:, :-1], W[:, -1]
            if it == self.iters - 1 or it % 5 == 0:
                pred = self.mu + bu[user_idx] + bi[item_idx] + np.einsum("ij,ij->i", P[user_idx], Q[item_idx])
                log.info("  ALS iter %d  train RMSE %.4f", it + 1, np.sqrt(np.mean((pred - r) ** 2)))
        self.P, self.Q = P.astype(np.float32), Q.astype(np.float32)
        self.bu, self.bi = bu.astype(np.float32), bi.astype(np.float32)
        return self

    def add_item(self) -> None:
        self.Q = np.vstack([self.Q, np.zeros((1, self.k), np.float32)])
        self.bi = np.append(self.bi, np.float32(0))

    def fold_in(self, rated: np.ndarray, ratings: np.ndarray) -> tuple[np.ndarray, float]:
        """Compute (p_u, b_u) for a user who is not in the training data."""
        if len(rated) == 0:
            return np.zeros(self.k, np.float32), 0.0
        X = np.hstack([self.Q[rated], np.ones((len(rated), 1), np.float32)]).astype(np.float64)
        y = ratings - self.mu - self.bi[rated]
        A = X.T @ X + self.reg * len(rated) * np.eye(self.k + 1)
        w = np.linalg.solve(A, X.T @ y)
        return w[:-1].astype(np.float32), float(w[-1])

    def predict_all(self, p: np.ndarray, b: float) -> np.ndarray:
        return self.mu + b + self.bi + self.Q @ p

    def score(self, rated: np.ndarray, ratings: np.ndarray) -> np.ndarray:
        p, b = self.fold_in(rated, ratings)
        return self.predict_all(p, b)


class ImplicitALS:
    """Weighted matrix factorisation for implicit feedback (Hu, Koren & Volinsky 2008).

    Explicit MF predicts *how many stars* a user would give, but for top-N ranking
    the strongest signal is *which* movies a user chooses to watch at all. Here
    every rated movie is a positive (p_ui = 1) with confidence c_ui = 1 + alpha * r_ui,
    and every unrated movie is a weak negative (p_ui = 0, c_ui = 1):

        min  sum_ui c_ui (p_ui - x_u . y_i)^2 + lam (||x_u||^2 + ||y_i||^2)

    solved with ALS: x_u = (Y'Y + Y'(C_u - I)Y + lam I)^-1 Y' C_u p_u.
    New users are folded in with the same closed form.
    """

    def __init__(self, factors: int = 64, reg: float = 10.0, alpha: float = 3.0, iterations: int = 12,
                 seed: int = 42):
        self.k, self.reg, self.alpha, self.iters, self.seed = factors, reg, alpha, iterations, seed

    def _half_step(self, M: sp.csr_matrix, F: np.ndarray) -> np.ndarray:
        FtF = F.T @ F
        eye = self.reg * np.eye(self.k)
        out = np.zeros((M.shape[0], self.k))
        for r in range(M.shape[0]):
            s, e = M.indptr[r], M.indptr[r + 1]
            if s == e:
                continue
            cols, conf = M.indices[s:e], 1.0 + self.alpha * M.data[s:e]
            Fi = F[cols]
            A = FtF + (Fi.T * (conf - 1.0)) @ Fi + eye
            out[r] = np.linalg.solve(A, Fi.T @ conf)
        return out

    def fit(self, user_idx, item_idx, rating, n_users, n_items) -> "ImplicitALS":
        R = sp.csr_matrix((rating.astype(np.float64), (user_idx, item_idx)), shape=(n_users, n_items))
        Rt = R.T.tocsr()
        rng = np.random.default_rng(self.seed)
        Y = rng.normal(0, 0.01, (n_items, self.k))
        for it in range(self.iters):
            X = self._half_step(R, Y)
            Y = self._half_step(Rt, X)
        log.info("  implicit ALS: %d iterations done", self.iters)
        self.Y = Y.astype(np.float32)
        self.YtY = (Y.T @ Y)
        return self

    def add_item(self) -> None:
        self.Y = np.vstack([self.Y, np.zeros((1, self.k), np.float32)])

    def score(self, rated: np.ndarray, ratings: np.ndarray) -> np.ndarray:
        if len(rated) == 0:
            return np.zeros(self.Y.shape[0], dtype=np.float32)
        Yi = self.Y[rated].astype(np.float64)
        conf = 1.0 + self.alpha * ratings.astype(np.float64)
        A = self.YtY + (Yi.T * (conf - 1.0)) @ Yi + self.reg * np.eye(self.k)
        x = np.linalg.solve(A, Yi.T @ conf)
        return (self.Y @ x).astype(np.float32)
