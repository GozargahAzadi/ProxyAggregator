"""Scoring: proximity to Iran is the main factor.

Measured latency comes from a US GitHub runner, so it gets low weight;
it mainly proves the config works, not how fast it is from Iran.
"""
from __future__ import annotations

import math

from .geo import proximity_score

# Weights sum to 1.0 for the pre-test score (latency added after testing).
W_PROXIMITY = 0.45
W_SOURCE = 0.20
W_CONSENSUS = 0.15
W_FRESHNESS = 0.10
W_SECURITY = 0.10


def security_score(security: str, protocol: str) -> float:
    if security == "reality":
        return 1.0
    if security == "tls":
        return 0.85
    if protocol in ("shadowsocks", "vmess"):
        return 0.5  # protocol-native encryption, no TLS camouflage
    return 0.2


def freshness_score(last_seen: float, now: float) -> float:
    age_h = max(0.0, (now - last_seen) / 3600.0)
    return round(math.exp(-age_h / 48.0), 3)


def pretest_score(*, country: str | None, max_source_weight: float,
                  source_count: int, last_seen: float, now: float,
                  security: str, protocol: str) -> float:
    consensus = min(1.0, math.log1p(source_count) / math.log1p(6))
    score = (
        W_PROXIMITY * proximity_score(country)
        + W_SOURCE * min(1.0, max_source_weight / 10.0)
        + W_CONSENSUS * consensus
        + W_FRESHNESS * freshness_score(last_seen, now)
        + W_SECURITY * security_score(security, protocol)
    )
    return round(score, 4)


def final_score(pretest: float, latency_ms: float | None) -> float:
    """Add a small latency bonus (max +0.05); proximity stays dominant."""
    if latency_ms is None:
        return pretest
    bonus = 0.05 * math.exp(-latency_ms / 1500.0)
    return round(pretest + bonus, 4)
