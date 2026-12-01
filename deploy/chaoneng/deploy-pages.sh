#!/usr/bin/env bash
# deploy-pages.sh —— 把能力档案网页发布到 https://k12.chaoneng.net/atlas/，并装好「这一条有问题」收集服务
#
# 1. 本机：能力档案五道检查 → 生成网页（build/atlas-site/atlas）
# 2. 传到服务器暂存目录，校验文件数
# 3. 服务器：旧版移成 atlas.bak，新版换上（目录切换是瞬间的）
# 4. 服务器：收集服务和 nginx 片段有变化才装（先备份到 /var/backups/k12-atlas/<时间>/；
#    nginx -t 不通过或告警数变多，就只回滚本模块自己的两个文件）
# 5. 外网核验
#
# 本模块在服务器上只有这些文件：
#   /var/www/k12-atlas/atlas/                       网页（上一版在 atlas.bak）
#   /etc/nginx/snippets/k12-chaoneng-atlas.conf     location /atlas/ 与 /atlas-feedback/
#   /etc/nginx/conf.d/k12-chaoneng-atlas.conf       限流区（http 层）
#   /opt/k12-atlas/feedback_server.py               收集服务代码
#   /etc/systemd/system/k12-atlas-feedback.service  systemd 服务（127.0.0.1:28741，MemoryMax=64M）
#   /var/lib/k12-atlas/feedback.jsonl               收到的反馈（导出：tools/atlas/export_feedback.py）
#
# 回滚网页：ssh 上去 sudo rm -rf /var/www/k12-atlas/atlas && sudo mv /var/www/k12-atlas/atlas.bak /var/www/k12-atlas/atlas
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "── 1. 检查并生成"
python3 tools/atlas/check_atlas.py | tail -1
python3 tools/atlas/build_pages.py
python3 tools/atlas/build_status.py   # 2.0 目标看板 /atlas/status/
python3 tools/atlas/check_public.py build/atlas-site   # 公开产物里不许有草稿、待审内容
N=$(find build/atlas-site/atlas -type f | wc -l | tr -d ' ')
INFRA=build/atlas-site/infra
rm -rf "$INFRA" && mkdir -p "$INFRA"
cp tools/atlas/feedback_server.py deploy/chaoneng/k12-atlas-feedback.service \
   deploy/chaoneng/k12-chaoneng-atlas.conf deploy/chaoneng/k12-chaoneng-atlas.http.conf "$INFRA"/

echo "── 2. 上传（网页 $N 个文件）"
"${SSH[@]}" "$H" "mkdir -p ~/k12-atlas-staging/atlas ~/k12-atlas-staging/atlas-infra"
rsync -az --delete -e "${SSH[*]}" build/atlas-site/atlas/ "$H":k12-atlas-staging/atlas/
rsync -az --delete -e "${SSH[*]}" "$INFRA"/ "$H":k12-atlas-staging/atlas-infra/
R=$("${SSH[@]}" "$H" "find ~/k12-atlas-staging/atlas -type f | wc -l")
[ "$R" = "$N" ] || { echo "✗ 远端文件数 $R ≠ 本地 $N"; exit 1; }

echo "── 3. 切换网页"
"${SSH[@]}" "$H" 'set -e; sudo -n true
  sudo mkdir -p /var/www/k12-atlas
  sudo rm -rf /var/www/k12-atlas/atlas.new && sudo cp -a ~/k12-atlas-staging/atlas /var/www/k12-atlas/atlas.new
  sudo chown -R www-data:www-data /var/www/k12-atlas/atlas.new
  if [ -d /var/www/k12-atlas/atlas ]; then sudo rm -rf /var/www/k12-atlas/atlas.bak; sudo mv /var/www/k12-atlas/atlas /var/www/k12-atlas/atlas.bak; fi
  sudo mv /var/www/k12-atlas/atlas.new /var/www/k12-atlas/atlas
  echo "  已切换（上一版在 /var/www/k12-atlas/atlas.bak）"'

echo "── 4. 收集服务与 nginx"
"${SSH[@]}" "$H" 'bash -s' <<'REMOTE'
set -euo pipefail
S=$HOME/k12-atlas-staging/atlas-infra
BK=/var/backups/k12-atlas/$(date +%Y%m%d-%H%M%S)
PY=/opt/k12-atlas/feedback_server.py
UNIT=/etc/systemd/system/k12-atlas-feedback.service
SN=/etc/nginx/snippets/k12-chaoneng-atlas.conf
CD=/etc/nginx/conf.d/k12-chaoneng-atlas.conf

backup() { sudo mkdir -p "$BK"; if [ -f "$1" ]; then sudo cp -a "$1" "$BK/$(basename "$1").$2"; fi; }

# 4a 收集服务
if sudo cmp -s "$S/feedback_server.py" "$PY" && sudo cmp -s "$S/k12-atlas-feedback.service" "$UNIT"; then
  echo "  收集服务：没有变化"
else
  backup "$PY" py; backup "$UNIT" unit
  sudo install -d -m 0755 /opt/k12-atlas
  sudo install -m 0644 -o root -g root "$S/feedback_server.py" "$PY"
  sudo install -m 0644 -o root -g root "$S/k12-atlas-feedback.service" "$UNIT"
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet k12-atlas-feedback
  sudo systemctl restart k12-atlas-feedback
  echo "  收集服务：已更新并重启（备份在 $BK）"
fi
ok=0; for i in $(seq 1 10); do
  if curl -sf --max-time 2 http://127.0.0.1:28741/atlas-feedback/health >/dev/null; then ok=1; break; fi; sleep 1
done
[ $ok = 1 ] && echo "  收集服务：本机健康检查 ✓" || { echo "  ✗ 收集服务没起来"; sudo journalctl -u k12-atlas-feedback -n 20 --no-pager; exit 1; }

# 4b nginx：只动本模块自己的两个文件
if sudo cmp -s "$S/k12-chaoneng-atlas.conf" "$SN" && sudo cmp -s "$S/k12-chaoneng-atlas.http.conf" "$CD"; then
  echo "  nginx：没有变化"
else
  if before_out=$(sudo nginx -t 2>&1); then :; else echo "  ✗ 改动前 nginx -t 就不通过，不动"; echo "$before_out"; exit 1; fi
  before=$(printf '%s\n' "$before_out" | grep -c '\[warn\]' || true)
  had_sn=0; had_cd=0; [ -f "$SN" ] && had_sn=1; [ -f "$CD" ] && had_cd=1
  backup "$SN" snippet; backup "$CD" confd
  sudo install -m 0644 -o root -g root "$S/k12-chaoneng-atlas.conf" "$SN"
  sudo install -m 0644 -o root -g root "$S/k12-chaoneng-atlas.http.conf" "$CD"
  if after_out=$(sudo nginx -t 2>&1); then rc=0; else rc=1; fi
  after=$(printf '%s\n' "$after_out" | grep -c '\[warn\]' || true)
  echo "  nginx -t 告警：改动前 $before 条，改动后 $after 条"
  if [ $rc != 0 ] || [ "$after" -gt "$before" ]; then
    echo "  ✗ nginx 检查不通过或告警变多，回滚本模块文件"; printf '%s\n' "$after_out" | tail -5
    if [ $had_sn = 1 ]; then sudo cp -a "$BK/$(basename "$SN").snippet" "$SN"; else sudo rm -f "$SN"; fi
    if [ $had_cd = 1 ]; then sudo cp -a "$BK/$(basename "$CD").confd" "$CD"; else sudo rm -f "$CD"; fi
    sudo nginx -t 2>&1 | tail -1
    exit 1
  fi
  sudo systemctl reload nginx
  echo "  nginx：已更新并 reload（备份在 $BK）"
fi
REMOTE

echo "── 5. 外网核验"
ids=$(python3 - <<'PY'
import json
for f in ('math', 'chinese', 'physics'):
    for l in open('atlas/capabilities/%s.jsonl' % f, encoding='utf-8'):
        c = json.loads(l)
        if not c['status']['deprecated']:
            print(c['id']); break
PY
)
fail=0
for u in /atlas/ $(for i in $ids; do echo /atlas/$i/; done) /atlas/subjects/math/ /atlas/grades/5/ /atlas/grades/high/ /atlas/grades/11/ /atlas/status/ /atlas/assets/atlas.css /atlas-feedback/health; do
  c=$(curl -s -o /dev/null -w '%{http_code} %{content_type}' --max-time 40 "https://k12.chaoneng.net$u"); printf '  %-34s %s\n' "$u" "$c"
  [[ "$c" == 200* ]] || fail=1
done
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 https://k12.chaoneng.net/atlas/ca_NOTEXIST/); printf '  %-34s %s（应为 404）\n' /atlas/ca_NOTEXIST/ "$c"
[ "$c" = 404 ] || fail=1
[ $fail = 0 ] && echo "✓ 能力档案页上线" || { echo "✗ 有失败项"; exit 1; }
