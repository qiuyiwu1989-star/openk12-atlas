#!/usr/bin/env bash
# deploy-api.sh —— 把 2.0 开放接口发布到 https://k12.chaoneng.net/api/
#
# 1. 本机：能力档案五道检查 → 生成静态接口（build/atlas-api）
# 2. 传到服务器暂存目录，校验文件数
# 3. 服务器：旧版移成 .bak，新版换上（目录切换是瞬间的）
# 4. 外网核验
# nginx 的 /api/ 段见 k12.chaoneng.net.conf；第一次发布前要先把那份配置换上去。
# 回滚：ssh 上去 sudo rm -rf /var/www/k12-atlas/api && sudo mv /var/www/k12-atlas/api.bak /var/www/k12-atlas/api
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "── 1. 检查并生成"
python3 tools/atlas/check_atlas.py | tail -1
python3 tools/atlas/build_api.py
python3 tools/atlas/check_public.py build/atlas-api   # 公开产物里不许有草稿、待审内容
N=$(find build/atlas-api -type f | wc -l | tr -d ' ')

# 核对明文表格，并验证每个工作簿只含同一份公开数据及字段字典。
python3 tools/atlas/check_public.py build/atlas-api/v1/download/tables
python3 tools/atlas/check_subject_tables.py build/atlas-api/v1/download/tables

echo "── 2. 上传（$N 个文件）"
"${SSH[@]}" "$H" "mkdir -p ~/k12-atlas-staging/api"
rsync -az --delete -e "${SSH[*]}" build/atlas-api/ "$H":k12-atlas-staging/api/
R=$("${SSH[@]}" "$H" "find ~/k12-atlas-staging/api -type f | wc -l")
[ "$R" = "$N" ] || { echo "✗ 远端文件数 $R ≠ 本地 $N"; exit 1; }

echo "── 3. 切换"
"${SSH[@]}" "$H" 'set -e; sudo -n true
  sudo mkdir -p /var/www/k12-atlas
  sudo rm -rf /var/www/k12-atlas/api.new && sudo cp -a ~/k12-atlas-staging/api /var/www/k12-atlas/api.new
  sudo chown -R www-data:www-data /var/www/k12-atlas/api.new
  if [ -d /var/www/k12-atlas/api ]; then sudo rm -rf /var/www/k12-atlas/api.bak; sudo mv /var/www/k12-atlas/api /var/www/k12-atlas/api.bak; fi
  sudo mv /var/www/k12-atlas/api.new /var/www/k12-atlas/api
  echo "  已切换（上一版在 /var/www/k12-atlas/api.bak）"'

echo "── 4. 外网核验"
fail=0
for u in /api/ /api/v1/index.json /api/v1/capabilities/ca_26TqD3kA.json /api/v1/subjects/math.json /api/v1/grades/5.json /api/v1/search.json /api/v1/download/relations.jsonl \
         /api/v1/monitoring.json /api/v1/paths/ca_3uHyEjN5.json /api/v1/download/tables/index.json /api/v1/download/tables/math.xlsx; do
  c=$(curl -s -o /dev/null -w '%{http_code} %{content_type}' --max-time 40 "https://k12.chaoneng.net$u"); printf '  %-42s %s\n' "$u" "$c"
  [[ "$c" == 200* ]] || fail=1
done
curl -sI --max-time 20 https://k12.chaoneng.net/api/v1/index.json | grep -qi 'access-control-allow-origin: \*' && echo "  跨域头 ✓" || { echo "  跨域头 ✗"; fail=1; }
[ $fail = 0 ] && echo "✓ 接口上线" || { echo "✗ 有失败项"; exit 1; }
