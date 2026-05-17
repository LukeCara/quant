from .base import Scraper
from .http import HttpScraper

__all__ = ["Scraper", "HttpScraper", "make_scraper"]


def make_scraper(cfg) -> Scraper:
    """根据配置返回 Scraper 实例。browser 模式按需 lazy import 避免硬依赖 playwright。"""
    if cfg.mode == "http":
        return HttpScraper(
            user_agents=cfg.user_agents,
            timeout_sec=cfg.request_timeout_sec,
        )
    if cfg.mode == "browser":
        from .browser import BrowserScraper  # lazy import

        return BrowserScraper(
            user_agents=cfg.user_agents,
            timeout_sec=cfg.request_timeout_sec,
        )
    raise ValueError(f"unknown scraper mode: {cfg.mode}")
