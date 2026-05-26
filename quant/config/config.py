from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from ..alert.email import SmtpSettings


class ScraperCfg(BaseModel):
    interval_sec: float = 30
    jitter_sec: float = 5
    request_timeout_sec: float = 10
    max_concurrency: int = 2   # 同时抓取的股票数（并发标签页上限）
    user_agents: list[str] = Field(default_factory=list)
    headless: bool = True


class StockCfg(BaseModel):
    code: str
    market: Literal["SH", "SZ"]
    name: str = ""   # 股票名称，仅用于邮件提醒展示；缺省时邮件只显示代码


class StrategyCfg(BaseModel):
    name: str
    params: dict = Field(default_factory=dict)


class AlertCfg(BaseModel):
    cooldown_min: int = 30
    to: str
    subject_prefix: str = "[Quant]"


class StorageCfg(BaseModel):
    db_path: str = "data/quant.db"


class Config(BaseModel):
    scraper: ScraperCfg
    stocks: list[StockCfg]
    strategies: list[StrategyCfg]
    alert: AlertCfg
    storage: StorageCfg


def load_config(path: str | Path = "config.yaml") -> Config:
    load_dotenv()  # 把 .env 注入 os.environ
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return Config(**raw)


def load_smtp_settings() -> SmtpSettings:
    """从环境变量读 SMTP 凭证。缺失字段会抛 KeyError，runner 启动时立即暴露。"""
    return SmtpSettings(
        host=os.environ["SMTP_HOST"],
        port=int(os.environ["SMTP_PORT"]),
        user=os.environ["SMTP_USER"],
        password=os.environ["SMTP_PASS"],
        from_addr=os.environ.get("SMTP_FROM", os.environ["SMTP_USER"]),
    )
