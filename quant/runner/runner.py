from __future__ import annotations

import asyncio
import random
from datetime import date, datetime, time

import chinese_calendar
from loguru import logger

from ..alert import EmailAlerter
from ..config import Config, load_config, load_smtp_settings
from ..scraper import make_scraper
from ..scraper.base import Scraper
from ..storage import Storage
from ..strategies import StrategyContext, get_strategy
from ..strategies.base import Strategy


# A 股连续竞价：工作日 09:30–11:30、13:00–15:00。
# 不含 09:15–09:25 集合竞价。节假日（含调休）通过 chinese_calendar.is_workday 识别。
_MORNING_OPEN = time(9, 30)
_MORNING_CLOSE = time(11, 30)
_AFTERNOON_OPEN = time(13, 0)
_AFTERNOON_CLOSE = time(15, 0)

# chinese_calendar 按年发版，当前覆盖到 2026。落入未覆盖年份时回退到仅周末判断，
# 同时打一次 WARNING 提醒升级；用集合去重避免每 30s 刷屏。
_warned_uncovered_dates: set[date] = set()


def _is_workday(d: date) -> bool:
    try:
        return chinese_calendar.is_workday(d)
    except NotImplementedError:
        if d not in _warned_uncovered_dates:
            logger.warning(
                f"chinese_calendar 未覆盖 {d}，回退到仅周末判断；请升级 chinese-calendar"
            )
            _warned_uncovered_dates.add(d)
        return d.weekday() < 5


def _is_a_share_trading_now(now: datetime) -> bool:
    if not _is_workday(now.date()):
        return False
    t = now.time()
    return (_MORNING_OPEN <= t <= _MORNING_CLOSE) or (_AFTERNOON_OPEN <= t <= _AFTERNOON_CLOSE)


def _build_strategies(cfg: Config) -> list[Strategy]:
    out: list[Strategy] = []
    for s in cfg.strategies:
        cls = get_strategy(s.name)
        out.append(cls(**s.params))
    return out


async def _scan_once(
    cfg: Config,
    scraper: Scraper,
    storage: Storage,
    strategies: list[Strategy],
    alerter: EmailAlerter | None,
) -> None:
    # 抓取阶段并发（同一浏览器多标签页），用信号量限制同时抓取数；
    # 入库 + 策略评估阶段串行处理结果 —— Storage 是同步 sqlite，串行写避免并发写库。
    sem = asyncio.Semaphore(cfg.scraper.max_concurrency)

    async def _fetch(stock):
        async with sem:
            return await scraper.fetch(stock.code, stock.market)

    results = await asyncio.gather(
        *(_fetch(stock) for stock in cfg.stocks),
        return_exceptions=True,
    )

    for stock, snap in zip(cfg.stocks, results):
        if isinstance(snap, Exception):
            logger.error(f"scan failed for {stock.market}{stock.code}: {snap!r}")
            continue
        try:
            storage.insert_snapshot(snap)
            logger.info(
                f"{stock.market}{stock.code} @ {snap.last_price} "
                f"bids={len(snap.bids)} asks={len(snap.asks)}"
            )
            ctx = StrategyContext(
                stock_code=stock.code, now=snap.ts, storage=storage
            )
            for strat in strategies:
                sig = strat.evaluate(ctx)
                if sig is None:
                    continue
                sid = storage.insert_signal(sig)
                logger.info(f"signal: {sig.signal_type} {sig.stock_code} via {sig.strategy}")
                if alerter is not None:
                    alerter.send_if_not_cooling(sid, sig, stock.name)
        except Exception:
            logger.exception(f"process failed for {stock.market}{stock.code}")


async def main(config_path: str = "config.yaml") -> None:
    cfg = load_config(config_path)
    storage = Storage(cfg.storage.db_path)
    storage.init_schema()
    scraper = make_scraper(cfg.scraper)

    # SMTP 凭证缺失 → 仅日志告警，但 scrape/store/analyze 仍可运行
    try:
        smtp = load_smtp_settings()
        alerter: EmailAlerter | None = EmailAlerter(
            smtp=smtp,
            to_addr=cfg.alert.to,
            storage=storage,
            cooldown_min=cfg.alert.cooldown_min,
            subject_prefix=cfg.alert.subject_prefix,
        )
        logger.info(f"email alerts enabled, recipient={cfg.alert.to}")
    except KeyError as e:
        logger.warning(f"SMTP env not configured ({e}); signals will be stored but not emailed")
        alerter = None

    strategies = _build_strategies(cfg)
    logger.info(
        f"loaded {len(strategies)} strategies, watching {len(cfg.stocks)} stocks, "
        f"interval={cfg.scraper.interval_sec}s"
    )

    was_trading: bool | None = None
    try:
        while True:
            is_trading = _is_a_share_trading_now(datetime.now())
            if is_trading != was_trading:
                logger.info("market open, scanning" if is_trading else "market closed, idle")
                was_trading = is_trading
            if is_trading:
                await _scan_once(cfg, scraper, storage, strategies, alerter)
            sleep_s = cfg.scraper.interval_sec + random.uniform(0, cfg.scraper.jitter_sec)
            logger.debug(f"sleep {sleep_s:.1f}s")
            await asyncio.sleep(sleep_s)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("stopping...")
    finally:
        await scraper.aclose()
        storage.close()
