#!/usr/bin/env bash
# deploy-mcp.sh —— 把 AI 工具接口（远程 MCP，公开档，只读）发布到 https://k12.chaoneng.net/mcp
#
# 1. 本机：用 atlas/ 起一个临时服务，走真 HTTP 跑一遍 mcp-atlas/check.py
# 2. 上传代码 + atlas 数据（能力档案、关系、诊断题、样例、搜索说法与教材映射）到服务器暂存目录
# 3. 服务器：备份本模块自己的文件 → 换上新版 → systemd 重启并自检 → 装 nginx 片段 → nginx -t
#    （不通过或告警数变多就只回滚本模块的文件）→ reload；顺带更新 /api/ 首页（tools/atlas/api-index.html）
# 4. 外网核验：mcp-atlas/check.py（加 RATELIMIT=1 再测限流）
#
# 服务器上本模块只有这些文件：
#   /opt/k12-atlas-mcp/                      代码 app/ + 数据 atlas/（上一版在 /opt/k12-atlas-mcp.bak）
#   /etc/systemd/system/k12-atlas-mcp.service
#   /etc/nginx/conf.d/k12-chaoneng-mcp.conf  限流区（http 层）
#   /etc/nginx/snippets/k12-chaoneng-mcp.conf location = /mcp
# 回滚：备份在服务器 /tmp/k12-atlas-mcp-backup-<时间>/，脚本出错时会自动恢复；
#   彻底下线：sudo rm /etc/nginx/snippets/k12-chaoneng-mcp.conf /etc/nginx/conf.d/k12-chaoneng-mcp.conf \
#             && sudo nginx -t && sudo systemctl reload nginx && sudo systemctl disable --now k12-atlas-mcp
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
PORT_LOCAL=18799

echo "── 1. 本机自检"
python3 mcp-atlas/server.py --port $PORT_LOCAL 2>/dev/null & PID=$!
trap 'kill $PID 2>/dev/null || true' EXIT
for i in $(seq 1 40); do curl -s -o /dev/null "http://127.0.0.1:$PORT_LOCAL/healthz" && break; sleep 0.25; done
python3 mcp-atlas/check.py --url "http://127.0.0.1:$PORT_LOCAL/mcp" | tail -1
kill $PID 2>/dev/null || true; wait $PID 2>/dev/null || true; trap - EXIT

echo "── 2. 上传"
ST=$(mktemp -d); trap 'rm -rf "$ST"' EXIT
mkdir -p "$ST/pkg/app" "$ST/pkg/atlas" "$ST/conf"
cp mcp-atlas/server.py "$ST/pkg/app/"
cp atlas/manifest.json atlas/relations.jsonl "$ST/pkg/atlas/"
cp -R atlas/capabilities "$ST/pkg/atlas/"
for rel in companion/diagnostics.jsonl companion/diagnostics-2.jsonl samples/anchors.jsonl \
           i18n/search-terms.jsonl textbooks/lessons.jsonl mappings/lesson-capabilities.jsonl; do
  mkdir -p "$ST/pkg/atlas/$(dirname "$rel")"
  cp "atlas/$rel" "$ST/pkg/atlas/$rel"
done
cp mcp-atlas/deploy/k12-atlas-mcp.service mcp-atlas/deploy/nginx-http.conf mcp-atlas/deploy/nginx-snippet.conf "$ST/conf/"
cp tools/atlas/api-index.html "$ST/conf/"
N=$(find "$ST/pkg" -type f | wc -l | tr -d ' ')
"${SSH[@]}" "$H" "mkdir -p ~/k12-atlas-mcp-staging"
rsync -az --delete -e "${SSH[*]}" "$ST/" "$H":k12-atlas-mcp-staging/
R=$("${SSH[@]}" "$H" "find ~/k12-atlas-mcp-staging/pkg -type f | wc -l")
[ "$R" = "$N" ] || { echo "✗ 远端文件数 $R ≠ 本地 $N"; exit 1; }
echo "  $N 个文件"

echo "── 3. 安装"
"${SSH[@]}" "$H" 'bash -s' <<'REMOTE'
set -euo pipefail
S=~/k12-atlas-mcp-staging
APP=/opt/k12-atlas-mcp
UNIT=/etc/systemd/system/k12-atlas-mcp.service
NG_HTTP=/etc/nginx/conf.d/k12-chaoneng-mcp.conf
NG_SNIP=/etc/nginx/snippets/k12-chaoneng-mcp.conf
API_INDEX=/var/www/k12-atlas/api/index.html
BK=/tmp/k12-atlas-mcp-backup-$(date +%Y%m%d-%H%M%S)
sudo -n true 2>/dev/null || { echo "✗ sudo 需要密码 —— 停"; exit 1; }
warns() { sudo nginx -t 2>&1 | grep -E '\[(warn|emerg)\]' | sed -E 's/^[0-9\/: ]+\[/[/; s/[0-9]+#[0-9]+: //' | sort; }
health() { curl -s --noproxy '*' --max-time 2 http://127.0.0.1:18700/healthz | grep -q '"ok": true'; }

sudo nginx -t >/dev/null 2>&1 || { echo "✗ 动手前 nginx -t 就不通过 —— 不碰"; exit 1; }
mkdir -p "$BK"; warns > "$BK/warn-before.txt"
echo "  动手前 nginx 告警 $(wc -l < "$BK/warn-before.txt") 条 · 备份 → $BK"
for f in "$UNIT" "$NG_HTTP" "$NG_SNIP" "$API_INDEX"; do
  if sudo test -f "$f"; then sudo cp -a "$f" "$BK/$(basename "$f").old"; else : > "$BK/$(basename "$f").absent"; fi
done
restore() {  # 只恢复本模块自己的文件
  for f in "$@"; do
    b="$BK/$(basename "$f")"
    if [ -f "$b.old" ]; then sudo cp -a "$b.old" "$f"; elif [ -f "$b.absent" ]; then sudo rm -f "$f"; fi
  done
}

# 3a. 代码和数据：目录整体切换
sudo rm -rf "$APP.new"; sudo mkdir -p "$APP.new"
sudo cp -a "$S/pkg/." "$APP.new/"
sudo chown -R root:root "$APP.new"; sudo chmod -R a+rX,go-w "$APP.new"
if [ -d "$APP" ]; then sudo rm -rf "$APP.bak"; sudo mv "$APP" "$APP.bak"; fi
sudo mv "$APP.new" "$APP"

# 3b. systemd
sudo install -m 644 "$S/conf/k12-atlas-mcp.service" "$UNIT"
sudo systemctl daemon-reload
sudo systemctl enable k12-atlas-mcp >/dev/null 2>&1
sudo systemctl restart k12-atlas-mcp
i=0; until health; do
  i=$((i+1))
  if [ $i -ge 40 ]; then
    echo "✗ 服务起不来 —— 恢复上一版"; sudo journalctl -u k12-atlas-mcp -n 20 --no-pager || true
    restore "$UNIT"; sudo systemctl daemon-reload
    if [ -d "$APP.bak" ]; then sudo rm -rf "$APP"; sudo mv "$APP.bak" "$APP"; sudo systemctl restart k12-atlas-mcp || true
    else sudo systemctl disable --now k12-atlas-mcp || true; fi
    exit 1
  fi
  sleep 0.5
done
echo "  服务 k12-atlas-mcp 已运行：$(curl -s --noproxy '*' http://127.0.0.1:18700/healthz)"
echo "  内存 $(systemctl show k12-atlas-mcp -p MemoryCurrent --value | awk '{printf "%.0f MB", $1/1048576}') / 上限 $(systemctl show k12-atlas-mcp -p MemoryMax --value | awk '{printf "%.0f MB", $1/1048576}')"

# 3c. nginx：只动本模块的两个文件
sudo install -m 644 "$S/conf/nginx-http.conf" "$NG_HTTP"
sudo install -m 644 "$S/conf/nginx-snippet.conf" "$NG_SNIP"
if ! sudo nginx -t >/dev/null 2>&1; then
  echo "✗ nginx -t 不通过 —— 回滚本模块的 nginx 文件"; sudo nginx -t 2>&1 | tail -3
  restore "$NG_HTTP" "$NG_SNIP"; sudo nginx -t >/dev/null 2>&1 && sudo systemctl reload nginx; exit 1
fi
warns > "$BK/warn-after.txt"
if ! diff -q "$BK/warn-before.txt" "$BK/warn-after.txt" >/dev/null; then
  echo "✗ nginx 告警有变化 —— 回滚本模块的 nginx 文件"; diff "$BK/warn-before.txt" "$BK/warn-after.txt" || true
  restore "$NG_HTTP" "$NG_SNIP"; sudo nginx -t >/dev/null 2>&1 && sudo systemctl reload nginx; exit 1
fi
sudo systemctl reload nginx
echo "  nginx 已重载 · 告警 $(wc -l < "$BK/warn-after.txt") 条（未变）"

# 3d. /api/ 首页（与 build_api.py 拷进去的是同一个文件）
if [ -d "$(dirname "$API_INDEX")" ]; then
  sudo install -m 644 -o www-data -g www-data "$S/conf/api-index.html" "$API_INDEX"; echo "  /api/ 首页已更新"
fi
REMOTE

echo "── 4. 外网核验"
sleep 1
if [ "${RATELIMIT:-0}" = 1 ]; then python3 mcp-atlas/check.py --ratelimit; else python3 mcp-atlas/check.py; fi
