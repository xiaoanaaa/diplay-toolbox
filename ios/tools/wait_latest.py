# -*- coding: utf-8 -*-
"""等某个 workflow 最近一次 run 跑完并下载产物（不重新触发）。

用法:
    GITHUB_TOKEN=xxx python wait_latest.py build-ipa.yml 20
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gh_token import resolve_token  # noqa: E402
import wait_run  # noqa: E402

WF = sys.argv[1] if len(sys.argv) > 1 else "build-ipa.yml"
MINUTES = int(sys.argv[2]) if len(sys.argv) > 2 else 20
TOKEN = resolve_token()
if not TOKEN:
    raise SystemExit("缺少 GITHUB_TOKEN")

runs = wait_run.api(
    "/repos/%s/%s/actions/runs?per_page=10" % (wait_run.OWNER, wait_run.REPO), TOKEN
)
picked = None
for r in runs.get("workflow_runs", []):
    if r.get("path", "").endswith(WF):
        picked = r
        break

if not picked:
    raise SystemExit("没有 %s 的运行记录" % WF)

print("run=%s sha=%s status=%s" % (picked["id"], (picked.get("head_sha") or "")[:8], picked["status"]))
sys.argv = ["wait_run.py", str(picked["id"]), str(MINUTES)]
sys.exit(wait_run.main())
