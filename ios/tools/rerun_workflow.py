# -*- coding: utf-8 -*-
"""手动触发某个 workflow（workflow_dispatch），并等它跑完、下载产物。

用法:
    GITHUB_TOKEN=xxx python rerun_workflow.py simulator.yml [等待分钟]
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from gh_token import resolve_token  # noqa: E402
import wait_run  # noqa: E402

WF = sys.argv[1] if len(sys.argv) > 1 else "simulator.yml"
WAIT = int(sys.argv[2]) if len(sys.argv) > 2 else 25
TOKEN = resolve_token()
if not TOKEN:
    raise SystemExit("缺少 GITHUB_TOKEN")


def api(method, path, payload=None):
    import json
    import urllib.request

    url = "https://api.github.com" + path
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "DiPlay-CI")
    if body:
        req.add_header("Content-Type", "application/json")
    with wait_run.OPENER.open(req, timeout=90) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


print("触发", WF)
api("POST", "/repos/%s/%s/actions/workflows/%s/dispatches" % (wait_run.OWNER, wait_run.REPO, WF),
    {"ref": "main", "inputs": {"wait_seconds": "10"}})

# dispatch 后 run 列表有延迟，轮询到出现新 run
import time  # noqa: E402

run_id = None
for _ in range(20):
    runs = api("GET", "/repos/%s/%s/actions/runs?per_page=5" % (wait_run.OWNER, wait_run.REPO))
    for r in runs.get("workflow_runs", []):
        if r.get("path", "").endswith(WF) and r.get("status") in ("queued", "in_progress"):
            run_id = r["id"]
            break
    if run_id:
        break
    time.sleep(5)

if not run_id:
    raise SystemExit("没找到刚触发的 run")

print("run_id =", run_id)
if WAIT > 0:
    sys.argv = ["wait_run.py", str(run_id), str(WAIT)]
    sys.exit(wait_run.main())
