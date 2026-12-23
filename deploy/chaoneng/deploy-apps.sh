#!/usr/bin/env bash
# deploy-apps.sh —— 把各个应用发布到 https://k12.chaoneng.net/apps/
#
# 1. 本机：打包（tools/atlas/build_apps.py → build/atlas-apps/apps，含量规、监测框架、成长档案示例、学伴追问库草稿；
#    顶栏页脚取自 web/design/index.html，设计系统 /assets/oka/ 由 deploy-home.sh 发布）
# 2. 传到服务器暂存目录，校验文件数
# 3. 服务器：旧版移成 apps.bak，新版换上（目录切换是瞬间的）
# 4. 服务器：nginx 片段有变化才装（先备份到 /var/backups/k12-atlas/<时间>/；
#    nginx -t 不通过或告警数变多，就只回滚本模块自己的片段）
# 5. 外网核验
#
# 本模块在服务器上只有这些文件：
#   /var/www/k12-atlas/apps/                      网页（上一版在 apps.bak）
#   /etc/nginx/snippets/k12-chaoneng-apps.conf    location /apps/
#
# 量规、监测框架合并进 main 之后，重新跑一遍本脚本即可（打包时会自动换成正式数据）。
# 回滚网页：ssh 上去 sudo rm -rf /var/www/k12-atlas/apps && sudo mv /var/www/k12-atlas/apps.bak /var/www/k12-atlas/apps
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "── 1. 打包"
python3 tools/atlas/build_apps.py "$@"
python3 tools/atlas/check_public.py build/atlas-apps   # 公开产物里不许有草稿、待审内容
OUT=build/atlas-apps/apps
N=$(find "$OUT" -type f | wc -l | tr -d ' ')
INFRA=build/atlas-apps/infra
rm -rf "$INFRA" && mkdir -p "$INFRA"
cp deploy/chaoneng/k12-chaoneng-apps.conf "$INFRA"/

echo "── 2. 上传（$N 个文件）"
"${SSH[@]}" "$H" "mkdir -p ~/k12-atlas-staging/apps ~/k12-atlas-staging/apps-infra"
rsync -az --delete -e "${SSH[*]}" "$OUT"/ "$H":k12-atlas-staging/apps/
rsync -az --delete -e "${SSH[*]}" "$INFRA"/ "$H":k12-atlas-staging/apps-infra/
R=$("${SSH[@]}" "$H" "find ~/k12-atlas-staging/apps -type f | wc -l")
[ "$R" = "$N" ] || { echo "✗ 远端文件数 $R ≠ 本地 $N"; exit 1; }

echo "── 3. 切换网页"
"${SSH[@]}" "$H" 'set -e; sudo -n true
  sudo mkdir -p /var/www/k12-atlas
  sudo rm -rf /var/www/k12-atlas/apps.new && sudo cp -a ~/k12-atlas-staging/apps /var/www/k12-atlas/apps.new
  sudo chown -R www-data:www-data /var/www/k12-atlas/apps.new
  if [ -d /var/www/k12-atlas/apps ]; then sudo rm -rf /var/www/k12-atlas/apps.bak; sudo mv /var/www/k12-atlas/apps /var/www/k12-atlas/apps.bak; b="上一版在 /var/www/k12-atlas/apps.bak"; else b="首次发布"; fi
  sudo mv /var/www/k12-atlas/apps.new /var/www/k12-atlas/apps
  echo "  已切换（$b）"'

echo "── 4. nginx"
"${SSH[@]}" "$H" 'bash -s' <<'REMOTE'
set -euo pipefail
S=$HOME/k12-atlas-staging/apps-infra
BK=/var/backups/k12-atlas/$(date +%Y%m%d-%H%M%S)
SN=/etc/nginx/snippets/k12-chaoneng-apps.conf
if sudo cmp -s "$S/k12-chaoneng-apps.conf" "$SN"; then
  echo "  nginx：没有变化"
else
  if before_out=$(sudo nginx -t 2>&1); then :; else echo "  ✗ 改动前 nginx -t 就不通过，不动"; echo "$before_out"; exit 1; fi
  before=$(printf '%s\n' "$before_out" | grep -c '\[warn\]' || true)
  had=0; [ -f "$SN" ] && had=1
  sudo mkdir -p "$BK"; [ $had = 1 ] && sudo cp -a "$SN" "$BK/k12-chaoneng-apps.conf.snippet"
  sudo install -m 0644 -o root -g root "$S/k12-chaoneng-apps.conf" "$SN"
  if after_out=$(sudo nginx -t 2>&1); then rc=0; else rc=1; fi
  after=$(printf '%s\n' "$after_out" | grep -c '\[warn\]' || true)
  echo "  nginx -t 告警：改动前 $before 条，改动后 $after 条"
  if [ $rc != 0 ] || [ "$after" -gt "$before" ]; then
    echo "  ✗ nginx 检查不通过或告警变多，回滚本模块片段"; printf '%s\n' "$after_out" | tail -5
    if [ $had = 1 ]; then sudo cp -a "$BK/k12-chaoneng-apps.conf.snippet" "$SN"; else sudo rm -f "$SN"; fi
    sudo nginx -t 2>&1 | tail -1
    exit 1
  fi
  sudo systemctl reload nginx
  echo "  nginx：已更新并 reload（备份在 $BK）"
fi
REMOTE

echo "── 5. 外网核验"
fail=0
for u in /apps/ /apps/teacher/ /apps/monitoring/ /apps/path/ /apps/portfolio/ /apps/companion/ \
         /apps/assets/apps.css /apps/assets/atlas.js /apps/data/rubrics.json /apps/data/monitoring.json /apps/data/portfolio.json /apps/data/probes.json; do
  c=$(curl -s -o /dev/null -w '%{http_code} %{content_type}' --max-time 40 "https://k12.chaoneng.net$u"); printf '  %-32s %s\n' "$u" "$c"
  [[ "$c" == 200* ]] || fail=1
done
# 页面引用的设计系统版本必须已在线上（由 deploy-home.sh 发布）
OV=$(python3 -c "import json;print(json.load(open('$OUT/data/build.json'))['oka'])")
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "https://k12.chaoneng.net/assets/oka/oka.css?v=$OV"); printf '  %-32s %s\n' "oka.css?v=$OV" "$c"
[ "$c" = 200 ] || fail=1
home=$(curl -s --max-time 20 https://k12.chaoneng.net/ || true)
if [[ "$home" != *"oka.css?v=$OV"* ]]; then echo "  ! 线上首页的 oka 版本不是 $OV，请先跑 deploy-home.sh"; fail=1; fi
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 https://k12.chaoneng.net/apps); printf '  %-32s %s（应为 301）\n' /apps "$c"
[ "$c" = 301 ] || fail=1
[ $fail = 0 ] && echo "✓ 应用上线" || { echo "✗ 有失败项"; exit 1; }
