from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from ..models import Market, Snapshot
from .http import (
    ASK_FIELDS,
    BID_FIELDS,
    EASTMONEY_QUOTE_URL,
    F_DECIMALS,
    F_LAST_PRICE,
    F_VOLUME,
    _ALL_FIELDS,
    _market_prefix,
    _parse_levels,
    _scale,
)


class BrowserScraper:
    """Playwright 版抓取器。

    走真实 Chromium 网络栈，命中 push2 同一接口。仅在 http 方案被反爬封禁时启用，
    通过 config.yaml 的 scraper.mode=browser 选择。Playwright 是可选依赖：
        uv pip install -e ".[browser]"
        uv run playwright install chromium
    """

    def __init__(self, user_agents: list[str], timeout_sec: float = 10.0):
        self._user_agents = user_agents or [
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ]
        self._timeout_ms = int(timeout_sec * 1000)
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None

    async def _ensure_browser(self) -> None:
        if self._context is not None:
            return
        from playwright.async_api import async_playwright  # lazy import

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._context = await self._browser.new_context(
            user_agent=random.choice(self._user_agents),
            extra_http_headers={"Referer": "https://quote.eastmoney.com/"},
        )

    async def aclose(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    async def fetch(self, code: str, market: Market) -> Snapshot:
        await self._ensure_browser()
        params = {
            "secid": f"{_market_prefix(market)}.{code}",
            "fields": _ALL_FIELDS,
            "_": str(int(datetime.now().timestamp() * 1000)),
        }
        resp = await self._context.request.get(
            EASTMONEY_QUOTE_URL, params=params, timeout=self._timeout_ms
        )
        if not resp.ok:
            raise RuntimeError(f"browser scrape failed: status={resp.status}")
        body = await resp.json()
        data = body.get("data") or {}
        if not data:
            raise RuntimeError(f"eastmoney returned no data for {market}{code}: {body}")

        decimals = int(data.get(F_DECIMALS) or 2)
        last_price = _scale(data.get(F_LAST_PRICE), decimals)
        vol_raw = data.get(F_VOLUME)
        volume = 0 if vol_raw in (None, "-", "") else int(vol_raw)

        return Snapshot(
            ts=datetime.now(),
            stock_code=code,
            market=market,
            last_price=last_price,
            volume=volume,
            bids=_parse_levels(data, BID_FIELDS, decimals),
            asks=_parse_levels(data, ASK_FIELDS, decimals),
            raw=data,
        )
