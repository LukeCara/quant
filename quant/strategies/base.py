from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Optional

from ..models import Signal
from ..storage import Storage


@dataclass
class StrategyContext:
    stock_code: str
    now: datetime
    storage: Storage


class Strategy(ABC):
    """所有策略基类。

    - 通过 @register('name') 注册到全局，runner 按 config 里的 name 加载。
    - evaluate 返回 Signal 表示触发；返回 None 表示无信号。
    """

    name: ClassVar[str]

    def __init__(self, **params):
        self.params = params

    @abstractmethod
    def evaluate(self, ctx: StrategyContext) -> Optional[Signal]: ...
