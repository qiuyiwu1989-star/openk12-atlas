#!/usr/bin/env bash
# deploy-home.sh —— 发布新首页、设计规范、共享样式和 3D/2D 图谱到 https://k12.chaoneng.net/
#
# 1. 本机：打包 web/home、web/design（oka.css、oka.js 加上内容哈希作为 ?v=），检查没有外部字体或 CDN
# 2. 本机：跑 tools/atlas/build_graph.py，从能力档案（atlas/）生成 3D、2D 图谱，放进 graph/
# 3. 传到服务器暂存目录，校验文件数
# 4. 服务器：home、design、assets/oka、graph 四个目录各自切换，上一版留在 *.bak
# 5. 服务器：nginx 片段有变化才装（先备份到 /var/backups/k12-atlas/<时间>/；
#    nginx -t 不通过或告警数变多，就只回滚本模块自己的片段）
# 6. 外网核验
#
# 本模块在服务器上只有这些文件：
#   /var/www/k12-atlas/home/ design/ assets/oka/ graph/      （上一版在同名 .bak）
#   /etc/nginx/snippets/k12-chaoneng-home.conf               location = / 、/design/、/assets/oka/、/3d/、/2d/、/graph/、旧地址改道
# 以前的 1.x 图谱副本在 /var/www/k12-atlas/legacy/，新片段不再指向它，确认新图谱没问题后可以手动删掉。
#
# 回滚网页：ssh 上去 for d in home design assets/oka graph; do sudo rm -rf /var/www/k12-atlas/$d && sudo mv /var/www/k12-atlas/$d.bak /var/www/k12-atlas/$d; done
# 回滚路由（首页回到旧 3D）：sudo rm /etc/nginx/snippets/k12-chaoneng-home.conf && sudo nginx -t && sudo systemctl reload nginx
set -euo pipefail
H=ubuntu@150.158.186.157
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$K")
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "── 1. 打包"
OUT=build/atlas-home
rm -rf "$OUT" && mkdir -p "$OUT/site/home" "$OUT/site/design" "$OUT/site/assets/oka" "$OUT/infra"
V=$(cat web/design/oka.css web/design/oka.js | shasum | cut -c1-8)
cp web/design/oka.css web/design/oka.js "$OUT/site/assets/oka/" && mkdir -p "$OUT/site/assets/oka/fonts" && cp web/design/fonts/*.woff2 "$OUT/site/assets/oka/fonts/"
sed "s/__OKA_V__/$V/g" web/home/index.html > "$OUT/site/home/index.html"
sed "s/__OKA_V__/$V/g" web/design/index.html > "$OUT/site/design/index.html"
cp deploy/chaoneng/k12-chaoneng-home.conf "$OUT/infra/"
# 国内可访问：不许引用外部样式、脚本、字体
if grep -nE '<link[^>]+rel="stylesheet"[^>]+href="(https?:)?//|<script[^>]+src="(https?:)?//' "$OUT"/site/home/index.html "$OUT"/site/design/index.html \
   || grep -nE '@import|url\((https?:)?//' "$OUT"/site/assets/oka/oka.css; then
  echo "✗ 发现外部资源引用"; exit 1
fi
grep -q "__OKA_V__" -r "$OUT/site" && { echo "✗ 版本号没替换"; exit 1; }
echo "  oka v=$V"

echo "── 2. 图谱（本地从能力档案生成，不再复制 1.x 副本）"
python3 tools/atlas/build_graph.py "$OUT/graph-build"
mv "$OUT/graph-build/graph" "$OUT/site/graph" && rm -rf "$OUT/graph-build"
for f in "$OUT"/site/graph/3d/index.html "$OUT"/site/graph/2d/index.html; do
  grep -q "中国 K12 素养图谱" "$f" || { echo "✗ $f 没有图谱名"; exit 1; }
  grep -qiE "yongle|永乐" "$f" && { echo "✗ $f 有旧品牌字样"; exit 1; }
  grep -q "assets/oka/oka.css?v=$V" "$f" || { echo "✗ $f 引用的 oka 版本和本次不一致"; exit 1; }
done
if grep -rnE '<script[^>]+src="(https?:)?//|<link[^>]+rel="(stylesheet|preload)"[^>]+href="(https?:)?//' "$OUT"/site/graph \
   || grep -rniE "yongle|永乐|tongxue\." "$OUT"/site/graph; then
  echo "✗ 图谱里有外部资源或旧品牌字样"; exit 1
fi
GD=$(cd "$OUT/site/graph" && ls data.*.js); GJ=$(cd "$OUT/site/graph" && ls graph.*.js); GC=$(cd "$OUT/site/graph" && ls graph.*.css)
N=$(find "$OUT/site" -type f | wc -l | tr -d ' ')
echo "  图谱数据 $GD · 共 $N 个文件"

echo "── 3. 上传"
"${SSH[@]}" "$H" "mkdir -p ~/k12-atlas-staging/home-site ~/k12-atlas-staging/home-infra"
rsync -az --delete -e "${SSH[*]}" "$OUT/site/" "$H":k12-atlas-staging/home-site/
rsync -az --delete -e "${SSH[*]}" "$OUT/infra/" "$H":k12-atlas-staging/home-infra/
R=$("${SSH[@]}" "$H" "find ~/k12-atlas-staging/home-site -type f | wc -l")
[ "$R" = "$N" ] || { echo "✗ 远端文件数 $R ≠ 本地 $N"; exit 1; }

echo "── 4. 切换网页"
"${SSH[@]}" "$H" 'set -e; sudo -n true
  S=~/k12-atlas-staging/home-site; W=/var/www/k12-atlas
  sudo mkdir -p $W/assets
  for d in home design assets/oka graph; do
    sudo rm -rf $W/$d.new && sudo cp -a $S/$d $W/$d.new
    sudo chown -R www-data:www-data $W/$d.new
    if [ -d $W/$d ]; then sudo rm -rf $W/$d.bak; sudo mv $W/$d $W/$d.bak; fi
    sudo mv $W/$d.new $W/$d
  done
  echo "  已切换 home design assets/oka graph（上一版在 *.bak）"'

echo "── 5. nginx"
"${SSH[@]}" "$H" 'bash -s' <<'REMOTE'
set -euo pipefail
S=$HOME/k12-atlas-staging/home-infra
BK=/var/backups/k12-atlas/$(date +%Y%m%d-%H%M%S)
SN=/etc/nginx/snippets/k12-chaoneng-home.conf
if sudo cmp -s "$S/k12-chaoneng-home.conf" "$SN"; then
  echo "  nginx：没有变化"
else
  if before_out=$(sudo nginx -t 2>&1); then :; else echo "  ✗ 改动前 nginx -t 就不通过，不动"; echo "$before_out"; exit 1; fi
  before=$(printf '%s\n' "$before_out" | grep -c '\[warn\]' || true)
  had=0; [ -f "$SN" ] && had=1
  sudo mkdir -p "$BK"; [ $had = 1 ] && sudo cp -a "$SN" "$BK/k12-chaoneng-home.conf.snippet"
  sudo install -m 0644 -o root -g root "$S/k12-chaoneng-home.conf" "$SN"
  if after_out=$(sudo nginx -t 2>&1); then rc=0; else rc=1; fi
  after=$(printf '%s\n' "$after_out" | grep -c '\[warn\]' || true)
  echo "  nginx -t 告警：改动前 $before 条，改动后 $after 条"
  if [ $rc != 0 ] || [ "$after" -gt "$before" ]; then
    echo "  ✗ nginx 检查不通过或告警变多，回滚本模块片段"; printf '%s\n' "$after_out" | tail -5
    if [ $had = 1 ]; then sudo cp -a "$BK/k12-chaoneng-home.conf.snippet" "$SN"; else sudo rm -f "$SN"; fi
    sudo nginx -t 2>&1 | tail -1
    exit 1
  fi
  sudo systemctl reload nginx
  echo "  nginx：已更新并 reload（备份在 $BK）"
fi
REMOTE

echo "── 6. 外网核验"
sleep 1
B=https://k12.chaoneng.net
fail=0
for u in / /design/ /3d/ /2d/ "/3d/?embed=1" /atlas/ /apps/ /api/ /api/v1/index.json /atlas/status/ \
         "/graph/$GD" "/graph/$GJ" "/graph/$GC" "/assets/oka/oka.css?v=$V" "/assets/oka/oka.js?v=$V"; do
  c=$(curl -s -o /dev/null -w '%{http_code} %{content_type}' --max-time 40 "$B$u"); printf '  %-30s %s\n' "$u" "$c"
  [[ "$c" == 200* ]] || fail=1
done
for pair in "/a/ca_04EZiCNZ/ $B/atlas/ca_04EZiCNZ/" "/list/ $B/atlas/" "/about/ $B/#about" "/3d $B/3d/" "/2d $B/2d/" "/index.html $B/"; do
  set -- $pair
  r=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 20 "$B$1"); printf '  %-30s %s\n' "$1" "$r"
  [ "$r" = "301 $2" ] || fail=1
done
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' -d '{}' "$B/mcp"); printf '  %-30s %s（只要不是 404）\n' "POST /mcp" "$c"
[ "$c" != 404 ] || fail=1
# /review/ 根目录本来就没有首页（403），只确认它没被本模块改成别的
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$B/review/"); printf '  %-30s %s（应为 403，与改动前一致）\n' /review/ "$c"
[ "$c" = 403 ] || fail=1
# 先存下来再 grep：管道里 grep -q 提前退出会让 curl 收到 SIGPIPE，pipefail 下误判失败
home=$(curl -s --max-time 20 "$B/")
[[ "$home" == *"assets/oka/oka.css?v=$V"* ]] || { echo "  ✗ 首页不是新版"; fail=1; }
[[ "$home" == *"/3d/?embed=1"* ]] || { echo "  ✗ 首页的全景图没用嵌入模式"; fail=1; }
for p in /3d/ /2d/; do
  pg=$(curl -s --max-time 20 "$B$p")
  [[ "$pg" == *"中国 K12 素养图谱"* ]] || { echo "  ✗ $p 没有图谱名"; fail=1; }
  [[ "$pg" == *"/graph/$GD"* ]] || { echo "  ✗ $p 不是这次生成的新页"; fail=1; }
  if printf '%s' "$pg" | grep -qiE 'yongle|永乐'; then echo "  ✗ $p 还有旧品牌字样"; fail=1; fi
done
[ $fail = 0 ] && echo "✓ 首页上线" || { echo "✗ 有失败项"; exit 1; }
