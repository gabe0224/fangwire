#!/usr/bin/env python3
"""Refresh FW_CALIB snapshot in app/index.html from locked_calls grade
(official Kalshi results). Run before deploy; buckets display in app."""
import json, os, re
from datetime import datetime, timezone
import locked_calls as lc

HERE = os.path.dirname(os.path.abspath(__file__))
reg = lc.build_registry(lc.load_rows())
results = {}
try:
    import settle_predictor as sp
    cache = sp.fetch_results(set(reg))
    results = {t: v["result"] for t, v in cache.items()
               if isinstance(v, dict) and v.get("result") in ("yes", "no")}
except Exception as e:
    print("results fetch skipped:", e)
g = lc.grade(reg, results)
calib = {"graded": (g["locked_graded"] or {}).get("n", 0),
         "buckets": g["by_confidence"], "by_minute": g["by_lock_minute"],
         "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
path = os.path.join(HERE, "app", "index.html")
h = open(path).read()
new = "const FW_CALIB=" + json.dumps(calib) + ";"
h2, n = re.subn(r"const FW_CALIB=\{.*?\};", new, h, count=1)
assert n == 1, "FW_CALIB not found"
open(path, "w").write(h2)
print("FW_CALIB:", new)
