#!/usr/bin/env bash
# 把工程推到 GitHub，触发云端 macOS 编译并产出 ipa
#
# 用法：
#   ./push.sh https://github.com/你的用户名/diplay-ios.git
#
# 前提：先在 GitHub 网页上建一个空仓库（不要勾 README / .gitignore / license）

set -euo pipefail

REPO="${1:-}"
if [ -z "$REPO" ]; then
  echo "用法: ./push.sh <仓库地址>"
  echo "例:   ./push.sh https://github.com/xiaoan/diplay-ios.git"
  exit 1
fi

cd "$(dirname "$0")"

# 中文路径下 git 会转义文件名，关掉
git config core.quotepath false

if [ ! -d .git ]; then
  git init -q
  git symbolic-ref HEAD refs/heads/main
  echo "已初始化仓库（分支 main）"
fi

git add -A
if git diff --cached --quiet; then
  echo "没有变更需要提交"
else
  git -c user.name="DiPlay Builder" -c user.email="builder@diplay.local" \
      commit -q -m "build: iOS 工程 + 云端打包流水线 $(date '+%Y-%m-%d %H:%M')"
  echo "已提交"
fi

if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$REPO"
else
  git remote add origin "$REPO"
fi

echo "推送到 $REPO ..."
git push -u origin main

echo
echo "=========================================="
echo "推送完成。接下来："
echo "  1. 打开 $REPO/actions"
echo "  2. 左侧点「Build iOS IPA」"
echo "  3. 右侧「Run workflow」→ 选 main → 绿色按钮"
echo "  4. 等 3~8 分钟，进那次运行，页面底部 Artifacts 下载"
echo "     · DiPlay-ipa-1.5.1  ← 这就是 ipa"
echo "     · build-log        ← 编译失败时看这个"
echo "=========================================="
