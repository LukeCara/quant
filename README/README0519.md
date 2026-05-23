# 项目框架文档（2026-05-19 快照）

## Changelog

- **2026-05-19** runner 主循环加入 A 股交易时段 gating：`_is_a_share_trading_now()` 工作日 09:30–11:30 / 13:00–15:00 之外直接跳过 `_scan_once`；通过 `chinese_calendar.is_workday()` 识别法定节假日 + 调休，未覆盖年份（≥2027）回退到仅周末判断并打一次性 WARNING。`pyproject.toml` 新增 `chinese-calendar>=1.10` 依赖；同时移除指向不存在文件的 `readme = "README.md"` 字段。
- **2026-05-19** 移除 HTTP 采集路径（`HttpScraper`、`scraper/http.py`、`ScraperCfg.mode`、`ScraperCfg.use_system_proxy`），`make_scraper()` 单路径返回 `BrowserScraper`；删除 `scripts/diag_*.py` 三个临时诊断脚本及空目录；`pyproject.toml` 移除 `httpx>=0.27`，`playwright>=1.45` 由 optional 升级为必装依赖；`config.yaml` 删去 `mode` 字段。
- **2026-05-18** 新增根目录 `run.sh` 启动脚本（包装 `uv run python -c "asyncio.run(main('config.yaml'))"`），同步更新「目录结构」与「运行方式」章节。
- **2026-05-17** 初始化框架文档，覆盖 config / models / scraper / strategies / storage / alert / runner 七大模块。

---

## 1. 项目简介

A 股量化交易信号提示系统：**东方财富数据采集 + 策略评估 + 邮件提醒**（来源 `pyproject.toml:4`）。

- 按固定间隔轮询股票实时行情（含 5 档买卖盘）
- 把每次快照与产出的信号落库（SQLite）
- 多策略可插拔，命中后通过邮件提醒（带冷却防刷屏）

适用场景：盯盘辅助、低频量化信号验证。

> **采集方式说明**：东方财富在 2026Q2 关掉了 `push2.eastmoney.com/api/qt/stock/get` 这个曾经最常用的 5 档行情接口（直接调 socket hang up，JSONP 注入 403）。因此本项目唯一的采集路径是 Playwright 真实浏览器渲染 `quote.eastmoney.com/{sh|sz}{code}.html` 行情页、扫 DOM 拿数据。

---

## 2. 目录结构

```
quant/
├── __init__.py
├── config/
│   ├── __init__.py
│   └── config.py                   # Pydantic 配置模型 + YAML/.env 加载
├── models/
│   ├── __init__.py
│   └── models.py                   # Snapshot / Signal / OrderBookLevel 数据类
├── scraper/
│   ├── __init__.py                 # make_scraper 工厂（单路径返回 BrowserScraper）
│   ├── base.py                     # Scraper 协议接口
│   └── browser.py                  # BrowserScraper（Playwright DOM 抓取，唯一实现）
├── strategies/
│   ├── __init__.py                 # 导出 get_strategy / register
│   ├── base.py                     # Strategy 抽象基类 + StrategyContext
│   ├── registry.py                 # 装饰器注册机制
│   └── order_book_imbalance.py     # 订单簿不平衡度策略
├── storage/
│   ├── __init__.py
│   └── storage.py                  # SQLite 持久化（snapshots / signals 表）
├── alert/
│   ├── __init__.py
│   └── email.py                    # EmailAlerter（SMTP + 冷却）
└── runner/
    ├── __init__.py
    └── runner.py                   # 异步主循环：_scan_once / main
```

仓库根目录另有：

- `run.sh` — 启动脚本（`uv run` 调起 `quant.runner.main("config.yaml")`）
- `config.yaml` — 运行时配置（轮询间隔、股票池、策略参数、告警邮箱、DB 路径）
- `.env.example` — SMTP 凭证模板
- `pyproject.toml` — 依赖与包构建
- `data/` — SQLite 数据库默认目录（运行时生成）

---

## 3. 模块职责

| 模块 | 职责 |
|---|---|
| `config` | 加载 YAML 配置与 `.env`；Pydantic 模型做校验 |
| `models` | 核心数据结构：`Snapshot`（订单簿+价格）、`Signal`（信号）、`OrderBookLevel`（一档买卖盘） |
| `scraper` | 实时抓取东方财富行情；Playwright DOM 单一实现 |
| `strategies` | 接收上下文，输出 BUY/SELL 信号；通过装饰器注册插件化 |
| `storage` | SQLite 持久化快照与信号；供策略查询近 N 条快照 |
| `alert` | SMTP 邮件通知；按 `(code, strategy, signal_type)` 维度做冷却 |
| `runner` | 异步主循环：抓取 → 入库 → 策略评估 → 告警 |

---

## 4. 关键 API 索引

### `quant/config/config.py`
- `ScraperCfg`、`StockCfg`、`StrategyCfg`、`AlertCfg`、`StorageCfg`、`Config` — Pydantic 配置模型
- `load_config(path)` — 读取 YAML 并返回 `Config`（同时 `load_dotenv()`）
- `load_smtp_settings()` — 从环境变量读 SMTP 凭证（缺失即抛 `KeyError`）

### `quant/models/models.py`
- `OrderBookLevel(price, volume)` — 单档买/卖盘
- `Snapshot(ts, stock_code, market, last_price, volume, bids, asks, raw)` — 一次抓取快照
- `Signal(ts, stock_code, strategy, signal_type, reason, evidence)` — 产出信号

### `quant/scraper/`
- `Scraper`（`base.py`）— 协议接口：`fetch(code, market) -> Snapshot` + `aclose()`
- `BrowserScraper`（`browser.py`）— 基于 Playwright 真实导航 `quote.eastmoney.com` 行情页，等待 `.sider_quote_price .mm` 5 档表格渲染后用 `page.evaluate()` 一次性扫 DOM。playwright/browser/context 全程复用，每次 fetch 新建 page、结束 close
- `make_scraper(cfg)`（`__init__.py`）— 工厂方法，直接返回 `BrowserScraper(user_agents, request_timeout_sec, headless)`

### `quant/strategies/`
- `Strategy`（`base.py`）— 抽象基类，子类实现 `evaluate(ctx) -> Optional[Signal]`
- `StrategyContext(stock_code, now, storage)` — 评估上下文
- `register(name)` / `get_strategy(name)`（`registry.py`）— 注册与查找
- `OrderBookImbalanceStrategy`（`order_book_imbalance.py`）— 订单簿不平衡度策略
  - `pressure = Σbid_vol[1..5] / (Σbid_vol[1..5] + Σask_vol[1..5])`
  - 近 `window` 个快照 `pressure` 全 > `buy_threshold` → BUY
  - 近 `window` 个快照 `pressure` 全 < `sell_threshold` → SELL

### `quant/storage/storage.py`
- `Storage(db_path)` — SQLite 封装，构造时自动建目录
- `init_schema()` — 建 `snapshots` 与 `signals` 表（含索引）
- `insert_snapshot(snap)` / `insert_signal(sig)` — 写入并返回主键
- `recent_snapshots(code, n)` — 取最近 N 条（返回按时间正序，便于策略消费）
- `last_emailed_at(code, strategy, signal_type)` — 冷却查询
- `mark_signal_emailed(signal_id, when)` — 标记已发邮件

### `quant/alert/email.py`
- `SmtpSettings(host, port, user, password, from_addr)` — SMTP 凭证
- `EmailAlerter.send_if_not_cooling(signal_id, sig)` — 冷却内跳过；否则发邮件并标记

### `quant/runner/runner.py`
- `_is_a_share_trading_now(now)` — 是否处于 A 股连续竞价时段（含调休、节假日）
- `_is_workday(date)` — 基于 `chinese_calendar.is_workday`，未覆盖年份回退到 `weekday() < 5` 并打一次性 WARNING
- `_build_strategies(cfg)` — 按配置实例化策略列表
- `_scan_once(cfg, scraper, storage, strategies, alerter)` — 单轮：抓→存→评估→告警，异常按股票隔离
- `main(config_path="config.yaml")` — 异步入口；主循环 30s±5s tick，每轮先判 `_is_a_share_trading_now`，闭市/节假日跳过 `_scan_once`；状态翻转时打一条 INFO 日志（`market open, scanning` / `market closed, idle`）；SMTP 缺失则降级为仅日志

---

## 5. 配置说明

### `config.yaml`

```yaml
scraper:
  interval_sec: 30        # 轮询间隔（秒）
  jitter_sec: 5           # 随机抖动，避免规律请求被识别
  request_timeout_sec: 20 # 真实页面渲染需要时间
  headless: true          # 调试时改 false 可看真实窗口
  user_agents: [...]      # 轮换 UA 列表

stocks:                   # 关注的股票池
  - code: "000885"
    market: SZ            # SH | SZ

strategies:               # 启用策略 + 参数
  - name: order_book_imbalance
    params:
      buy_threshold: 0.65
      sell_threshold: 0.35
      window: 3

alert:
  cooldown_min: 30        # 同 (股票, 策略, 方向) 冷却分钟数
  to: "user@example.com"
  subject_prefix: "[Quant]"

storage:
  db_path: "data/quant.db"
```

> `ScraperCfg` 不再有 `mode` 与 `use_system_proxy` 字段。如果从旧版升级，请把 `config.yaml` 里的 `mode: ...` / `use_system_proxy: ...` 行删掉（Pydantic 默认会拒绝未知字段）。

### `.env` 必需变量（来自 `.env.example`）

| 变量 | 说明 |
|---|---|
| `SMTP_HOST` | 邮件服务器（如 `smtp.gmail.com`） |
| `SMTP_PORT` | 端口（如 `587`） |
| `SMTP_USER` | 登录用户名 |
| `SMTP_PASS` | 应用专用密码 / 授权码 |
| `SMTP_FROM` | 发件人（可选，缺省 = `SMTP_USER`） |

SMTP 凭证缺失时，`runner` 仍可正常抓取/入库/评估，仅跳过邮件告警。

---

## 6. 数据流（端到端）

```
┌─────────┐  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│ main()  │→│ scraper.fetch    │→│ storage.insert_  │→│ strategy.evaluate│
│ 配置加载 │  │ (Playwright DOM) │  │  snapshot        │  │ (读 recent_      │
└─────────┘  └──────────────────┘  └──────────────────┘  │  snapshots)      │
                                                          └────────┬─────────┘
                                                                   │
                                ┌──────────────────┐  ┌───────────▼──────────┐
                                │ 邮件 (SMTP)       │←│ alerter.send_if_     │
                                │ + mark_emailed   │  │  not_cooling         │
                                └──────────────────┘  └───────────▲──────────┘
                                                                  │
                                                       ┌──────────┴────────┐
                                                       │ storage.insert_   │
                                                       │  signal           │
                                                       └───────────────────┘
                                                                  ▲
                                                       Signal(BUY/SELL) or None
```

关键节奏：`while True` → 判 `_is_a_share_trading_now` → 交易中则 `_scan_once` → `await asyncio.sleep(interval_sec + jitter)`。

交易时段判断：工作日 09:30–11:30 / 13:00–15:00，通过 `chinese_calendar.is_workday()` 排除法定节假日 + 处理调休（如某个周六实际是工作日、某个周一是调休假日）。闭市时段主循环仍按 30s tick 醒来，但 **不调用 scraper / storage / strategy / alerter**，节省 Playwright 启动成本与无意义的 0 值入库。

非交易时段如果强行跑（手动绕过 gating）：DOM 中所有买卖盘 cell 显示 `-`，`BrowserScraper` 约定返回 0 值而非抛错，策略层按"空盘"处理。

---

## 7. 依赖（`pyproject.toml`）

**必需**
- `playwright>=1.45` — Chromium 真实页面渲染（唯一采集后端）
- `pydantic>=2.7` — 配置与数据模型校验
- `pyyaml>=6.0` — YAML 解析
- `python-dotenv>=1.0` — `.env` 加载
- `loguru>=0.7` — 结构化日志
- `chinese-calendar>=1.10` — A 股交易日识别（法定节假日 + 调休）

Python: `>=3.12`；构建：`hatchling`。

> 不再有 optional dependencies。`httpx` 在 2026-05-19 移除。
> `chinese-calendar` 按年发版，当前装的 `1.11.0` 覆盖到 2026 年底；2027 年到来前执行 `uv lock --upgrade-package chinese-calendar` 拉新版即可，runner 已对未覆盖年份做了"回退周末判断 + WARNING"兜底，不会崩。

---

## 8. 运行方式

仓库根目录提供 `run.sh` 作为推荐入口（`pyproject.toml` 仍未声明 `[project.scripts]`）。

### 推荐：`run.sh`

```bash
./run.sh
# 或
bash run.sh
```

脚本内容（位于仓库根目录）：

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
uv run python -c "import asyncio; from quant.runner.runner import main; asyncio.run(main('config.yaml'))"
```

要点：
- `cd "$(dirname "$0")"` 保证从任意目录调用时工作目录都是仓库根（让 `config.yaml`、`data/` 等相对路径生效）
- `set -euo pipefail` 出错即停
- `Ctrl+C` 触发 `KeyboardInterrupt`，`runner.main` 走 `finally` 优雅关闭 scraper/storage

### 等价：直接调用 Python

```python
import asyncio
from quant.runner.runner import main

asyncio.run(main("config.yaml"))
```

### 启动前置

1. `cp .env.example .env` 并填入 SMTP 凭证（不填也能跑，仅无邮件）
2. 编辑 `config.yaml` 设置股票池与策略参数
3. `uv sync`（依赖安装，使用 `uv.lock`）
4. 首次运行前 `uv run playwright install chromium` 拉取浏览器二进制

---

## 9. 测试现状

仓库暂无 `tests/` 目录，也未在 `pyproject.toml` 中声明测试框架。后续迭代建议优先补充：

- `scraper`：用 Playwright 离线 HTML fixture 喂给 `_EXTRACT_JS`，验证 5 档解析
- `strategies`：构造 `Snapshot` 序列，断言 BUY/SELL/None
- `storage`：内存 SQLite (`:memory:`) 跑读写一致性

---

## 10. 后续迭代提示

- 每次对 `quant/` 下源代码或 `config.yaml` / `pyproject.toml` 有结构性改动时，由 Claude 询问是否同步生成 `README/README_<MMDD>.md`（规则见 `.claude/CLAUDE.md` 第 5 节）。
- 新版应在顶部 Changelog 追加变更摘要，按时间倒序排列。
