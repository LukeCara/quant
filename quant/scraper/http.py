from __future__ import annotations

import asyncio
import random
from datetime import datetime

import httpx

from ..models import Market, OrderBookLevel, Snapshot

EASTMONEY_QUOTE_URL = "https://push2.eastmoney.com/api/qt/stock/get"

# 5 档买卖盘字段（东方财富 push2 接口约定）
#   买1价=f19 量=f20   买2价=f17 量=f18   买3价=f15 量=f16
#   买4价=f13 量=f14   买5价=f11 量=f12
#   卖1价=f39 量=f40   卖2价=f37 量=f38   卖3价=f35 量=f36
#   卖4价=f33 量=f34   卖5价=f31 量=f32
BID_FIELDS = [("f19", "f20"), ("f17", "f18"), ("f15", "f16"), ("f13", "f14"), ("f11", "f12")]
ASK_FIELDS = [("f39", "f40"), ("f37", "f38"), ("f35", "f36"), ("f33", "f34"), ("f31", "f32")]

# 其他常用字段
F_LAST_PRICE = "f43"
F_VOLUME = "f47"           # 成交量(手)
F_DECIMALS = "f59"         # 价格小数位
F_CODE = "f57"
F_NAME = "f58"

_ALL_FIELDS = ",".join(
    {F_LAST_PRICE, F_VOLUME, F_DECIMALS, F_CODE, F_NAME}
    | {f for pair in BID_FIELDS + ASK_FIELDS for f in pair}
)


def _market_prefix(market: Market) -> str:
    return "1" if market == "SH" else "0"


def _scale(raw_value, decimals: int) -> float:
    """东方财富把价格按 10**decimals 放大。空盘档位以 '-' 表示。"""
    if raw_value in (None, "-", ""):
        return 0.0
    return float(raw_value) / (10**decimals)


def _parse_levels(
    payload: dict, fields: list[tuple[str, str]], decimals: int
) -> list[OrderBookLevel]:
    levels: list[OrderBookLevel] = []
    for price_key, vol_key in fields:
        price = _scale(payload.get(price_key), decimals)
        vol_raw = payload.get(vol_key)
        volume = 0 if vol_raw in (None, "-", "") else int(vol_raw)
        if price <= 0 and volume <= 0:
            continue  # 跳过空档
        levels.append(OrderBookLevel(price=price, volume=volume))
    return levels


class HttpScraper:
    def __init__(
        self,
        user_agents: list[str],
        timeout_sec: float = 10.0,
        use_system_proxy: bool = False,
    ):
        self._user_agents = user_agents or [
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ]
        # 默认 trust_env=False：东方财富是国内站点，VPN/Clash 代理常常会把请求路由到境外节点，
        # 反而导致 RemoteProtocolError。用户如需走代理可显式打开。
        self._client = httpx.AsyncClient(timeout=timeout_sec, trust_env=use_system_proxy)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, code: str, market: Market) -> Snapshot:
        params = {
            "secid": f"{_market_prefix(market)}.{code}",
            "fields": _ALL_FIELDS,
            "_": int(datetime.now().timestamp() * 1000),
        }
        headers = {
            "User-Agent": random.choice(self._user_agents),
            "Referer": "https://quote.eastmoney.com/",
            # 关掉 keep-alive：push2 接口偶尔会主动断开空闲连接，复用池里的死连接就会触发
            # RemoteProtocolError。30s 轮询节奏下不在乎 TCP 建连开销。
            "Connection": "close",
        }
        # 简易重试：连接被对端断开时（push2 有时会扔 RemoteProtocolError）重连重试
        last_err: Exception | None = None
        body = None
        for attempt in range(3):
            try:
                resp = await self._client.get(
                    EASTMONEY_QUOTE_URL, params=params, headers=headers
                )
                resp.raise_for_status()
                body = resp.json()
                break
            except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadTimeout) as e:
                last_err = e
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
        if body is None:
            raise RuntimeError(f"eastmoney request failed after retries: {last_err!r}")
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
