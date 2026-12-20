"""Evaluation metrics."""
from __future__ import annotations

import numpy as np


def rmse(pred: np.ndarray, true: np.ndarray) -> float:
    return float(np.sqrt(np.mean((pred - true) ** 2)))


def mae(pred: np.ndarray, true: np.ndarray) -> float:
    return float(np.mean(np.abs(pred - true)))


def ranking_metrics(top: np.ndarray, relevant: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorised Precision@k, Recall@k and NDCG@k (binary relevance).

    top: (n_users, k) recommended item indices, ranked.
    relevant: (n_users, n_items) boolean matrix of held-out relevant items.
    """
    hits = np.take_along_axis(relevant, top[:, :k], axis=1).astype(np.float64)
    n_rel = relevant.sum(axis=1)
    precision = hits.sum(1) / k
    recall = hits.sum(1) / np.maximum(n_rel, 1)
    discounts = 1.0 / np.log2(np.arange(2, k + 2))
    dcg = (hits * discounts).sum(1)
    ideal = np.array([discounts[: min(int(r), k)].sum() for r in n_rel])
    ndcg = dcg / np.maximum(ideal, 1e-9)
    return precision, recall, ndcg


def top_k(scores: np.ndarray, k: int) -> np.ndarray:
    """Row-wise top-k indices of a (n_users, n_items) matrix, ranked."""
    part = np.argpartition(-scores, k, axis=1)[:, :k]
    order = np.argsort(-np.take_along_axis(scores, part, axis=1), axis=1)
    return np.take_along_axis(part, order, axis=1)
