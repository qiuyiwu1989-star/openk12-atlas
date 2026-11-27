#!/usr/bin/env bash
# remote.sh —— 在 150.158.186.157 上以 ubuntu 运行（deploy.sh 用 ssh -t 调起）。
# 只新增 k12.chaoneng.net 自己的文件，不改其他站点的任何配置。
#
# 输入（deploy.sh 已 scp 到 /tmp/k12-chaoneng/）：
#   dist.tgz  k12.chaoneng.net.http.conf  k12.chaoneng.net.conf
#
# 回滚（任何阶段都适用）：
#   sudo rm -f /etc/nginx/sites-enabled/k12.chaoneng.net && sudo nginx -t && sudo systemctl reload nginx
set -euo pipefail

IN=/tmp/k12-chaoneng
SITE=k12.chaoneng.net
WEB=/var/www/$SITE
ACME=/var/www/k12-chaoneng-acme
AVAIL=/etc/nginx/sites-available/$SITE
ENABLED=/etc/nginx/sites-enabled/$SITE
TS=$(date +%Y%m%d-%H%M%S)
BK=/tmp/k12-chaoneng-backup-$TS
LE_ACCOUNT=8c4b80a8d827e944af63831ead405066
LE_SERVER=https://acme-v02.api.letsencrypt.org/directory

# sudo 必须免密；要密码就停，不在脚本里喂。
sudo -n true 2>/dev/null || { echo "✗ sudo 需要密码 —— 停。请在自己的终端里运行本脚本。"; exit 1; }

warns() { sudo nginx -t 2>&1 | grep -E '\[(warn|emerg)\]' | sed -E 's/^[0-9\/: ]+\[/[/; s/[0-9]+#[0-9]+: //' | sort; }

# nginx -t 失败时：撤掉本站、恢复备份里本站的旧文件（若有），重载，退出
undo() {
  echo "✗ $1 —— 撤回本站配置"
  sudo rm -f "$ENABLED"
  if [ -f "$BK/$SITE.avail" ]; then sudo cp -a "$BK/$SITE.avail" "$AVAIL"; sudo ln -sfn "$AVAIL" "$ENABLED"; fi
  sudo nginx -t && sudo systemctl reload nginx
  exit 1
}

echo "── 0. 前置检查与备份 → $BK"
for f in dist.tgz $SITE.http.conf $SITE.conf; do test -s "$IN/$f" || { echo "✗ 缺 $IN/$f"; exit 1; }; done
# 只允许是我们自己的文件占用这个域名
OTHERS=$(sudo grep -RlE "server_name[^;]*[[:space:]](www\.)?k12\.chaoneng\.net[[:space:];]" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | grep -v "/$SITE\$" || true)
[ -z "$OTHERS" ] || { echo "✗ 已有其他配置占用 k12.chaoneng.net：$OTHERS"; exit 1; }
sudo nginx -t >/dev/null 2>&1 || { echo "✗ 动手前 nginx -t 就不通过 —— 不碰"; sudo nginx -t; exit 1; }
mkdir -p "$BK"
warns > "$BK/warn-before.txt"
echo "  动手前告警 $(wc -l < "$BK/warn-before.txt") 条（已存 $BK/warn-before.txt）"
[ -f "$AVAIL" ] && sudo cp -a "$AVAIL" "$BK/$SITE.avail"
df -h /var | tail -1

echo "── 1. 解包站点并验货"
rm -rf /tmp/k12new && mkdir -p /tmp/k12new && tar xzf "$IN/dist.tgz" -C /tmp/k12new
test -s /tmp/k12new/index.html            || { echo '✗ 首页空'; exit 1; }
test -s /tmp/k12new/data/graph-data.js    || { echo '✗ 图数据缺失（首页会是空画布）'; exit 1; }
test -f /tmp/k12new/data/slice/index.json || { echo '✗ 分片缺失'; exit 1; }
test -s /tmp/k12new/data/manifest.json    || { echo '✗ manifest 缺失'; exit 1; }
for p in 2d list about; do test -s /tmp/k12new/$p/index.html || { echo "✗ /$p/ 缺失"; exit 1; }; done
N=$(find /tmp/k12new/a -name index.html | wc -l)
[ "$N" -gt 2800 ] || { echo "✗ 详情页只有 $N 个"; exit 1; }
echo "  详情页 $N 个 · 分片在 · 图数据在"
# 保留已发布的历史快照（CONTRACT：每个发布版本永久可取）
if [ -d "$WEB/data/v" ]; then sudo cp -n "$WEB"/data/v/*.tgz /tmp/k12new/data/v/ 2>/dev/null || true; fi
if [ -d "$WEB" ]; then sudo rm -rf "$WEB.bak"; sudo mv "$WEB" "$WEB.bak"; echo "  旧版已移到 $WEB.bak"; fi
sudo mv /tmp/k12new "$WEB"
sudo chown -R www-data:www-data "$WEB"
sudo mkdir -p "$ACME/.well-known/acme-challenge"

CERT=/etc/letsencrypt/live/$SITE/fullchain.pem
if sudo test -f "$CERT" && sudo openssl x509 -in "$CERT" -noout -ext subjectAltName 2>/dev/null | grep -q "DNS:www.$SITE"; then
  echo "── 2. 证书已存在且含 www，跳过签发"
else
  echo "── 2a. 启用 80 端口临时配置"
  sudo cp "$IN/$SITE.http.conf" "$AVAIL"
  sudo ln -sfn "$AVAIL" "$ENABLED"
  sudo nginx -t >/dev/null 2>&1 || undo "临时配置 nginx -t 不通过"
  sudo systemctl reload nginx
  # 自检 acme 路径真的由本站应答（带 Host 头打本机 80）
  echo ok | sudo tee "$ACME/.well-known/acme-challenge/selftest" >/dev/null
  # reload 是异步的：旧 worker 退场前请求可能还落在旧配置上，所以重试最多 10 秒
  acme_ok() { [ "$(curl -s --noproxy '*' -H "Host: $1" http://127.0.0.1/.well-known/acme-challenge/selftest)" = ok ]; }
  for h in "$SITE" "www.$SITE"; do
    i=0; until acme_ok "$h"; do i=$((i+1)); [ $i -ge 20 ] && undo "acme 自检失败（$h：$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' -H "Host: $h" http://127.0.0.1/.well-known/acme-challenge/selftest)）"; sleep 0.5; done
  done
  sudo rm -f "$ACME/.well-known/acme-challenge/selftest"

  echo "── 2b. certbot 签发（webroot，不改 nginx 配置）"
  sudo certbot certonly --webroot -w "$ACME" \
    -d "$SITE" -d "www.$SITE" --cert-name "$SITE" \
    --key-type ecdsa --non-interactive \
    --account "$LE_ACCOUNT" --server "$LE_SERVER" \
    --deploy-hook "systemctl reload nginx" \
    || undo "certbot 签发失败"
fi

echo "── 3. 换上正式配置"
sudo cp "$IN/$SITE.conf" "$AVAIL"
sudo ln -sfn "$AVAIL" "$ENABLED"
sudo nginx -t >/dev/null 2>&1 || { sudo nginx -t || true; undo "正式配置 nginx -t 不通过"; }
warns > "$BK/warn-after.txt"
if diff -q "$BK/warn-before.txt" "$BK/warn-after.txt" >/dev/null; then
  echo "  告警与动手前一致（$(wc -l < "$BK/warn-after.txt") 条），没有新增"
else
  echo "  ⚠ 告警有变化："; diff "$BK/warn-before.txt" "$BK/warn-after.txt" || true
fi
sudo systemctl reload nginx

echo "── 4. 本机冒烟（真正的验收在 Mac 外网）"
for u in / /2d/ /list/ /about/ /data/manifest.json /data/graph-data.js; do
  printf '  %-22s %s\n' "$u" "$(curl -sk -o /dev/null -w '%{http_code}' --resolve $SITE:443:127.0.0.1 https://$SITE$u)"
done
echo "✓ 完成。回滚：sudo rm -f $ENABLED && sudo nginx -t && sudo systemctl reload nginx"
