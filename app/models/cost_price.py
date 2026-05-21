from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostPrice:
    reference: str
    cost_price: float
    currency: str
    sample_size: int = 1
