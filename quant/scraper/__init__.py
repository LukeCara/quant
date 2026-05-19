from .base import Scraper
from .browser import BrowserScraper

__all__ = ["Scraper", "BrowserScraper", "make_scraper"]


def make_scraper(cfg) -> Scraper:
    return BrowserScraper(
        user_agents=cfg.user_agents,
        timeout_sec=cfg.request_timeout_sec,
        headless=cfg.headless,
    )
