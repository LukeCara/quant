from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Optional

from loguru import logger

from ..models import Signal
from ..storage import Storage


@dataclass
class SmtpSettings:
    host: str
    port: int
    user: str
    password: str
    from_addr: str


class EmailAlerter:
    def __init__(
        self,
        smtp: SmtpSettings,
        to_addr: str,
        storage: Storage,
        cooldown_min: int = 30,
        subject_prefix: str = "[Quant]",
    ):
        self.smtp = smtp
        self.to_addr = to_addr
        self.storage = storage
        self.cooldown = timedelta(minutes=cooldown_min)
        self.subject_prefix = subject_prefix

    def send_if_not_cooling(self, signal_id: int, sig: Signal, stock_name: str = "") -> bool:
        """检查冷却，未冷却时发送邮件并标记 emailed。返回是否真发了。"""
        last = self.storage.last_emailed_at(sig.stock_code, sig.strategy, sig.signal_type)
        now = datetime.now()
        if last is not None and now - last < self.cooldown:
            logger.info(
                f"skip email (cooling) {sig.stock_code} {sig.signal_type} "
                f"last={last.isoformat()} cooldown={self.cooldown}"
            )
            return False
        try:
            self._send(sig, stock_name)
        except Exception as e:
            logger.exception(f"email send failed: {e}")
            return False
        self.storage.mark_signal_emailed(signal_id, now)
        logger.info(f"sent email {sig.stock_code} {sig.signal_type}")
        return True

    def _build_message(self, sig: Signal, stock_name: str = "") -> EmailMessage:
        msg = EmailMessage()
        price_str = (
            f"@{sig.evidence.get('last_price'):.2f}"
            if isinstance(sig.evidence.get("last_price"), (int, float))
            else ""
        )
        # 有名称时展示 "名称(代码)"，否则只展示代码
        stock_label = f"{stock_name}({sig.stock_code})" if stock_name else sig.stock_code
        msg["Subject"] = (
            f"{self.subject_prefix} [{sig.signal_type}] {stock_label} "
            f"{price_str} ({sig.strategy})"
        )
        msg["From"] = self.smtp.from_addr
        msg["To"] = self.to_addr
        body_lines = [
            f"股票: {stock_label}",
            f"信号: {sig.signal_type}",
            f"策略: {sig.strategy}",
            f"时间: {sig.ts.isoformat()}",
            f"原因: {sig.reason}",
            "",
            "Evidence:",
        ]
        for k, v in sig.evidence.items():
            body_lines.append(f"  {k}: {v}")
        msg.set_content("\n".join(body_lines))
        return msg

    def _send(self, sig: Signal, stock_name: str = "") -> None:
        msg = self._build_message(sig, stock_name)
        context = ssl.create_default_context()
        with smtplib.SMTP(self.smtp.host, self.smtp.port, timeout=15) as server:
            server.starttls(context=context)
            server.login(self.smtp.user, self.smtp.password)
            server.send_message(msg)
