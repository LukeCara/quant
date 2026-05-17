from __future__ import annotations

import asyncio
import random
from datetime import datetime

from loguru import logger

from ..alert import EmailAlerter
from ..config import Config, load_config, load_smtp_settings
from ..scraper import make_scraper
from ..scraper.base import Scraper
from ..storage import Storage
from ..strategies import StrategyContext, get_strategy
from ..strategies.base import Strategy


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
    for stock in cfg.stocks:
        try:
            snap = await scraper.fetch(stock.code, stock.market)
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
                    alerter.send_if_not_cooling(sid, sig)
        except Exception:
            logger.exception(f"scan failed for {stock.market}{stock.code}")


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

    try:
        while True:
            await _scan_once(cfg, scraper, storage, strategies, alerter)
            sleep_s = cfg.scraper.interval_sec + random.uniform(0, cfg.scraper.jitter_sec)
            logger.debug(f"sleep {sleep_s:.1f}s")
            await asyncio.sleep(sleep_s)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("stopping...")
    finally:
        await scraper.aclose()
        storage.close()
