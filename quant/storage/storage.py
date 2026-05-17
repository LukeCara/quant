from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import OrderBookLevel, Signal, Snapshot

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    market TEXT NOT NULL,
    last_price REAL,
    volume INTEGER,
    bid_json TEXT,
    ask_json TEXT,
    raw_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_snap_code_ts ON snapshots(stock_code, ts);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    stock_code TEXT NOT NULL,
    strategy TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    reason TEXT,
    evidence_json TEXT,
    emailed INTEGER DEFAULT 0,
    emailed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sig_code_ts ON signals(stock_code, ts);
"""


def _levels_to_json(levels: list[OrderBookLevel]) -> str:
    return json.dumps([level.model_dump() for level in levels], ensure_ascii=False)


def _levels_from_json(text: str | None) -> list[OrderBookLevel]:
    if not text:
        return []
    return [OrderBookLevel(**item) for item in json.loads(text)]


class Storage:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def insert_snapshot(self, snap: Snapshot) -> int:
        cur = self._conn.execute(
            """INSERT INTO snapshots (ts, stock_code, market, last_price, volume, bid_json, ask_json, raw_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                snap.ts.isoformat(),
                snap.stock_code,
                snap.market,
                snap.last_price,
                snap.volume,
                _levels_to_json(snap.bids),
                _levels_to_json(snap.asks),
                json.dumps(snap.raw, ensure_ascii=False),
            ),
        )
        self._conn.commit()
        return cur.lastrowid or 0

    def recent_snapshots(self, stock_code: str, n: int) -> list[Snapshot]:
        rows = self._conn.execute(
            """SELECT ts, stock_code, market, last_price, volume, bid_json, ask_json, raw_json
               FROM snapshots WHERE stock_code = ? ORDER BY ts DESC LIMIT ?""",
            (stock_code, n),
        ).fetchall()
        snapshots = [
            Snapshot(
                ts=datetime.fromisoformat(r["ts"]),
                stock_code=r["stock_code"],
                market=r["market"],
                last_price=r["last_price"],
                volume=r["volume"] or 0,
                bids=_levels_from_json(r["bid_json"]),
                asks=_levels_from_json(r["ask_json"]),
                raw=json.loads(r["raw_json"]) if r["raw_json"] else {},
            )
            for r in rows
        ]
        snapshots.reverse()  # 返回时按时间正序，方便策略消费
        return snapshots

    def insert_signal(self, sig: Signal) -> int:
        cur = self._conn.execute(
            """INSERT INTO signals (ts, stock_code, strategy, signal_type, reason, evidence_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                sig.ts.isoformat(),
                sig.stock_code,
                sig.strategy,
                sig.signal_type,
                sig.reason,
                json.dumps(sig.evidence, ensure_ascii=False),
            ),
        )
        self._conn.commit()
        return cur.lastrowid or 0

    def last_emailed_at(
        self, stock_code: str, strategy: str, signal_type: str
    ) -> Optional[datetime]:
        row = self._conn.execute(
            """SELECT emailed_at FROM signals
               WHERE stock_code = ? AND strategy = ? AND signal_type = ? AND emailed = 1
               ORDER BY emailed_at DESC LIMIT 1""",
            (stock_code, strategy, signal_type),
        ).fetchone()
        if not row or not row["emailed_at"]:
            return None
        return datetime.fromisoformat(row["emailed_at"])

    def mark_signal_emailed(self, signal_id: int, when: datetime) -> None:
        self._conn.execute(
            "UPDATE signals SET emailed = 1, emailed_at = ? WHERE id = ?",
            (when.isoformat(), signal_id),
        )
        self._conn.commit()
