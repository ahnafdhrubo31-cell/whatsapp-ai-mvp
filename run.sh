#!/bin/bash
# MVP চালানো: .venv না থাকলে বানায়, তারপর uvicorn চালায়
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
if [ ! -f .env ]; then cp .env.example .env; fi
exec .venv/bin/uvicorn app.main:app --reload --port 8000
