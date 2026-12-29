#!/bin/sh
# One-command FANGWIRE scan with AI second voice (CryptoBERT +
# LightGBM shadow). Automation-ready: no manual steps, no paid
# APIs/keys. Recurring schedule NOT set up — the maintainer hasn't
# approved one; this is the command a future cron would run.
# Falls back to system python (keyword-only, AI labeled
# unavailable) if the venv is missing.
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python signal_engine.py "$@"
else
  echo "[warn] .venv missing — AI voice unavailable, keyword scan only" >&2
  exec python3 signal_engine.py "$@"
fi
