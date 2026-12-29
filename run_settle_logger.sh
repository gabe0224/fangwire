#!/bin/sh
# Always-running settle-v1 logger with restart loop (no systemd/crontab
# on this VM). Start: setsid nohup ./run_settle_logger.sh >> settle_logger.out 2>&1 &
# Stop:  pkill -f run_settle_logger; pkill -f "settle_predictor.py daemon"
cd "$(dirname "$0")" || exit 1
while true; do
  python3 settle_predictor.py daemon
  echo "logger exited $(date -u +%FT%TZ), restarting in 10s" >&2
  sleep 10
done
