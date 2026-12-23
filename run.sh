#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.lock
(cd frontend && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
exec .venv/bin/python -m uvicorn backend.app.workflow.server:app --host 127.0.0.1 --port "${PORT:-8080}"
