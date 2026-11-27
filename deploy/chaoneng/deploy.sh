#!/usr/bin/env bash
# deploy.sh —— 从 Mac 把能力图谱发到 k12.chaoneng.net（150.158.186.157）。
#
# 为什么在服务器上构建：Mac 上没有 Node、Python 只有 3.9；服务器有 Node 22 / Python 3.14。
# 构建只在 ubuntu 的 ~/k12-build 里进行，不用 sudo、不碰任何站点。
# 真正动 nginx / 证书 / 站点目录的只有 remote.sh，它只新增 k12.chaoneng.net 自己的文件。
#
# 用法：bash deploy/chaoneng/deploy.sh
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SITE=k12.chaoneng.net

echo "── 1. 同步仓库到服务器 ~/k12-build"
rsync -az --delete --exclude dist -e "${SSH[*]}" "$ROOT"/ "$H":k12-build/

echo "── 2. 服务器上构建 + 本地闸（同 deploy/publish.sh）"
# SOURCE_DATE 固定为仓库里 manifest 的日期：数据没变就不该因为「今天构建」改日期，
# 否则 sync-docs 闸会因为 SPEC.md 里的旧日期拦下构建。
"${SSH[@]}" "$H" 'set -euo pipefail; cd ~/k12-build
  git checkout -q -- manifest.json
  export SOURCE_DATE=$(python3 -c "import json;print(json.load(open(\"manifest.json\"))[\"generatedAt\"])")
  bash deploy/build.sh > /tmp/k12-chaoneng-build.log 2>&1 || { tail -30 /tmp/k12-chaoneng-build.log; exit 1; }
  tail -3 /tmp/k12-chaoneng-build.log
  V=$(cat VERSION); test -f dist/data/v/$V.tgz || { echo "✗ 没有 v$V 快照"; exit 1; }
  N=$(find dist/a -name index.html | wc -l); [ "$N" -gt 2800 ] || { echo "✗ 详情页只有 $N"; exit 1; }
  test -s dist/data/graph-data.js || { echo "✗ 图数据缺失"; exit 1; }
  rm -rf /tmp/k12-chaoneng && mkdir -p /tmp/k12-chaoneng
  tar czf /tmp/k12-chaoneng/dist.tgz -C dist .
  cp deploy/chaoneng/k12.chaoneng.net.http.conf deploy/chaoneng/k12.chaoneng.net.conf deploy/chaoneng/remote.sh /tmp/k12-chaoneng/
  echo "  v$V · 详情页 $N · $(du -h /tmp/k12-chaoneng/dist.tgz | cut -f1)"'

echo "── 3. 上线（ssh -t，sudo 要密码会自己停下）"
ssh -t -o IdentitiesOnly=yes -i "$K" "$H" "bash /tmp/k12-chaoneng/remote.sh"

echo "── 4. 外网核验（从 Mac）"
fail=0
for u in / /2d/ /list/ /about/ /data/manifest.json /data/graph-data.js; do
  c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 40 "https://$SITE$u"); printf '  %-24s %s\n' "$u" "$c"
  [ "$c" = 200 ] || fail=1
done
r=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 40 "https://www.$SITE/")
echo "  www → $r"; [[ "$r" == "301 https://$SITE/" ]] || fail=1
for n in "$SITE" "www.$SITE"; do
  s=$(echo | openssl s_client -connect "$SITE:443" -servername "$n" 2>/dev/null | openssl x509 -noout -subject 2>/dev/null)
  echo "  证书($n): $s"; [[ "$s" == *"CN=$SITE"* || "$s" == *"CN = $SITE"* ]] || fail=1
done
[ $fail = 0 ] && echo "✓ 外网全部通过" || { echo "✗ 外网核验有失败项"; exit 1; }
