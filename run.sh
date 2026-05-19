#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

uv run python -c "import asyncio; from quant.runner.runner import main; asyncio.run(main('config.yaml'))"
