"""Calibration math helpers (inlined for standalone PrivaPrompt backend)."""

from __future__ import annotations

import math


def sigmoid(value: float) -> float:
    if value >= 0:
        exp_neg = math.exp(-value)
        return 1.0 / (1.0 + exp_neg)
    exp_pos = math.exp(value)
    return exp_pos / (1.0 + exp_pos)


def fit_platt(
    logits: list[float],
    ys: list[int],
    *,
    epochs: int = 200,
    lr: float = 0.05,
) -> tuple[float, float]:
    """Fit Platt parameters ``a, b`` for ``P = sigmoid(a * logit + b)``."""
    a, b = 1.0, 0.0
    n = max(1, len(logits))
    for _ in range(epochs):
        ga = gb = 0.0
        for logit_v, y in zip(logits, ys, strict=True):
            p = sigmoid(a * logit_v + b)
            err = p - y
            ga += err * logit_v
            gb += err
        a -= lr * (ga / n)
        b -= lr * (gb / n)
    return a, b


def ece(ys: list[int], probs: list[float], bins: int = 10) -> float:
    """Expected Calibration Error over equal-width probability bins."""
    if not ys:
        return 0.0
    bucket_tot = [0] * bins
    bucket_pos = [0] * bins
    bucket_prob = [0.0] * bins
    for y, p in zip(ys, probs, strict=True):
        idx = min(bins - 1, int(p * bins))
        bucket_tot[idx] += 1
        bucket_pos[idx] += y
        bucket_prob[idx] += p
    n = len(ys)
    err = 0.0
    for i in range(bins):
        if bucket_tot[i] == 0:
            continue
        conf = bucket_prob[i] / bucket_tot[i]
        acc = bucket_pos[i] / bucket_tot[i]
        err += (bucket_tot[i] / n) * abs(acc - conf)
    return err
