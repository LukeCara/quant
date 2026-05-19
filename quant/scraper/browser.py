from __future__ import annotations

import asyncio
import random
from datetime import datetime
from typing import Any

from ..models import Market, OrderBookLevel, Snapshot

# 东方财富个股行情页：5 档买卖盘在右侧 .sider_quote_price .mm table 里，
# 最新价 / 成交量在 .sider_brief table.t1。
# 注：/api/qt/stock/get 接口已被针对性下线（直接调返回 socket hang up，
# 即使在页面里以 <script> JSONP 注入也 403/connection refused），
# 所以只能走真实页面 DOM。
_PAGE_URL_TMPL = "https://quote.eastmoney.com/{prefix}{code}.html"

# JS 片段：从 DOM 抠 5 档 + 最新价 + 成交量。
# 设计准则：宁可返回 0 也不抛错 —— 闭市 / 停牌时所有 cell 都是 "-"，调用方按空盘处理。
_EXTRACT_JS = r"""
() => {
    const text = (el) => (el ? el.textContent.trim() : "");

    const parseNum = (s) => {
        if (!s || s === "-" || s === "--") return 0;
        // 价格不带万/亿；成交量大多是整数手数；保留 parseFloat 容错
        const cleaned = s.replace(/,/g, "").trim();
        const n = parseFloat(cleaned);
        return isFinite(n) ? n : 0;
    };

    // ====== 5 档买卖盘 ======
    // 表格顺序：卖五/四/三/二/一 → (中间一行广告) → 买一/二/三/四/五
    // 列：[label, 价格, 量(手), 委比%]
    const rows = document.querySelectorAll(".sider_quote_price .mm table tbody tr");
    const asks = [];   // 卖盘：从卖1（最深档=卖5？不，深档=卖5）。我们对齐 http.py 约定：
                       // BID_FIELDS / ASK_FIELDS 都是"从1档到5档"（即 1档在 list[0]）。
                       // DOM 顺序是 卖五→卖一，所以反着 push 进 asks，让 asks[0] 是卖一。
    const bids = [];
    for (const tr of rows) {
        const tds = tr.querySelectorAll("td");
        if (tds.length < 4) continue;  // 跳过广告行
        const label = text(tds[0]);
        const price = parseNum(text(tds[1]));
        const volume = parseNum(text(tds[2]));
        if (label.startsWith("卖")) {
            asks.push({label, price, volume});
        } else if (label.startsWith("买")) {
            bids.push({label, price, volume});
        }
    }
    // asks DOM 顺序：卖5,4,3,2,1 → 我们要 [卖1,卖2,卖3,卖4,卖5] → reverse
    asks.reverse();

    // ====== 最新价 / 成交量 ======
    // .sider_brief table.t1 的结构：
    //   row1: 最新: <v>  均价: <v>
    //   row3: 总手: <v>  金额: <v>
    // 这些 cell 文本形如 "最新：13.83"，需要切冒号
    let last_price = 0;
    let volume = 0;
    const briefTds = document.querySelectorAll(".sider_brief table.t1 td");
    for (const td of briefTds) {
        const t = text(td);
        if (t.startsWith("最新")) {
            const after = t.split(/[：:]/).slice(1).join(":").trim();
            last_price = parseNum(after);
        } else if (t.startsWith("总手")) {
            const after = t.split(/[：:]/).slice(1).join(":").trim();
            volume = Math.round(parseNum(after));
        }
    }

    return {last_price, volume, bids, asks};
}
"""


class BrowserScraper:
    """Playwright DOM 抓取器。

    走真实页面 https://quote.eastmoney.com/{sh|sz}{code}.html，等 JS 把 5 档买卖盘
    填进 .sider_quote_price 表格，再用 page.evaluate() 一次性扫 DOM 拿数据。

    背景：东方财富在 2026Q2 关掉了 push2.eastmoney.com/api/qt/stock/get 这个曾经
    最常用的 5 档接口（直接调 socket hang up；从页面里 JSONP 注入也 403）。
    其它 push2 接口（如 stock/details/get、stock/kline/get）仍可用，但都不含
    5 档深度。所以本类只能走 DOM。

    复用粒度：playwright/browser/context 全程复用；每次 fetch 新建 page，结束 close。
    """

    def __init__(
        self,
        user_agents: list[str],
        timeout_sec: float = 15.0,
        headless: bool = True,
    ):
        self._user_agents = user_agents or [
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ]
        self._timeout_ms = int(timeout_sec * 1000)
        self._headless = headless
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._lock = asyncio.Lock()

    async def _ensure_context(self) -> None:
        if self._context is not None:
            return
        async with self._lock:
            if self._context is not None:
                return
            from playwright.async_api import async_playwright  # lazy import

            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(headless=self._headless)
            self._context = await self._browser.new_context(
                user_agent=random.choice(self._user_agents),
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

    @staticmethod
    def _page_url(code: str, market: Market) -> str:
        prefix = "sh" if market == "SH" else "sz"
        return _PAGE_URL_TMPL.format(prefix=prefix, code=code)

    async def fetch(self, code: str, market: Market) -> Snapshot:
        await self._ensure_context()
        page = await self._context.new_page()
        try:
            url = self._page_url(code, market)
            await page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)

            # 等 JS 把 5 档面板渲染出来。开市时 .sider_quote_price 里会出现非 '-' 的价格；
            # 闭市/停牌时则一直是 '-'。我们等到任一档位有真实价 或 兜底超时。
            # 兜底超时按 timeout_sec / 2，避免在闭市场景拖死整轮 fetch。
            wait_ms = max(2_000, self._timeout_ms // 2)
            try:
                await page.wait_for_function(
                    """() => {
                        const cells = document.querySelectorAll(
                            ".sider_quote_price .mm table tbody tr td:nth-child(2)"
                        );
                        for (const c of cells) {
                            const t = (c.textContent || "").trim();
                            if (t && t !== "-" && t !== "--") return true;
                        }
                        return false;
                    }""",
                    timeout=wait_ms,
                )
            except Exception:
                # 超时通常意味着闭市或停牌 —— 不报错，继续走 evaluate 拿到 0 值
                pass

            extracted = await page.evaluate(_EXTRACT_JS)
        finally:
            await page.close()

        bids = [
            OrderBookLevel(price=float(lvl["price"]), volume=int(lvl["volume"]))
            for lvl in extracted.get("bids", [])
            if (lvl.get("price") or 0) > 0 or (lvl.get("volume") or 0) > 0
        ]
        asks = [
            OrderBookLevel(price=float(lvl["price"]), volume=int(lvl["volume"]))
            for lvl in extracted.get("asks", [])
            if (lvl.get("price") or 0) > 0 or (lvl.get("volume") or 0) > 0
        ]

        return Snapshot(
            ts=datetime.now(),
            stock_code=code,
            market=market,
            last_price=float(extracted.get("last_price") or 0.0),
            volume=int(extracted.get("volume") or 0),
            bids=bids,
            asks=asks,
            raw=extracted,
        )
