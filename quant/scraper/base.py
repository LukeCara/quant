from __future__ import annotations

from typing import Protocol

from ..models import Market, Snapshot


class Scraper(Protocol):
    async def fetch(self, code: str, market: Market) -> Snapshot: ...

    async def aclose(self) -> None: ...
