from __future__ import annotations

from typing import Optional

from ..models import Signal
from .base import Strategy, StrategyContext
from .registry import register


def _pressure(bids_vol_sum: int, asks_vol_sum: int) -> Optional[float]:
    total = bids_vol_sum + asks_vol_sum
    if total <= 0:
        return None
    return bids_vol_sum / total


@register("order_book_imbalance")
class OrderBookImbalanceStrategy(Strategy):
    """订单簿不平衡度策略。

    pressure = Σbid_vol[1..5] / (Σbid_vol[1..5] + Σask_vol[1..5])
    - 最近 window 个快照的 pressure 全部 > buy_threshold → BUY
    - 最近 window 个快照的 pressure 全部 < sell_threshold → SELL
    - 否则不出信号
    """

    def __init__(
        self,
        buy_threshold: float = 0.65,
        sell_threshold: float = 0.35,
        window: int = 3,
    ):
        super().__init__(
            buy_threshold=buy_threshold,
            sell_threshold=sell_threshold,
            window=window,
        )
        self.buy_threshold = buy_threshold
        self.sell_threshold = sell_threshold
        self.window = window

    def evaluate(self, ctx: StrategyContext) -> Optional[Signal]:
        snaps = ctx.storage.recent_snapshots(ctx.stock_code, self.window)
        if len(snaps) < self.window:
            return None

        pressures: list[float] = []
        for s in snaps:
            bid_v = sum(b.volume for b in s.bids)
            ask_v = sum(a.volume for a in s.asks)
            p = _pressure(bid_v, ask_v)
            if p is None:
                return None  # 任一档为空（非交易时段）即放弃
            pressures.append(p)

        latest = snaps[-1]
        evidence = {
            "pressures": [round(p, 4) for p in pressures],
            "last_price": latest.last_price,
            "window": self.window,
        }

        if all(p > self.buy_threshold for p in pressures):
            return Signal(
                ts=latest.ts,
                stock_code=ctx.stock_code,
                strategy=self.name,
                signal_type="BUY",
                reason=f"order book pressure {pressures} all > {self.buy_threshold}",
                evidence=evidence,
            )
        if all(p < self.sell_threshold for p in pressures):
            return Signal(
                ts=latest.ts,
                stock_code=ctx.stock_code,
                strategy=self.name,
                signal_type="SELL",
                reason=f"order book pressure {pressures} all < {self.sell_threshold}",
                evidence=evidence,
            )
        return None
