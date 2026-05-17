from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Market = Literal["SH", "SZ"]
SignalType = Literal["BUY", "SELL"]


class OrderBookLevel(BaseModel):
    price: float
    volume: int  # 手数


class Snapshot(BaseModel):
    ts: datetime
    stock_code: str
    market: Market
    last_price: float
    volume: int = 0
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    raw: dict = Field(default_factory=dict)


class Signal(BaseModel):
    ts: datetime
    stock_code: str
    strategy: str
    signal_type: SignalType
    reason: str
    evidence: dict = Field(default_factory=dict)
