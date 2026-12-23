#!/usr/bin/env bash
# upload_dir.sh <本地目录> <远端目录> —— 把一个目录整份传到服务器，适合文件多、线路慢或会断的情况。
#
# 打成一个 xz 包 → 切块 → 8 路并行上传，断了只重传没到的块 → 远端核对整包 SHA-256 → 解到新目录 → 换名。
# 任何一步失败，远端目录都保持原样。
set -euo pipefail
SRC="$1"; DST="$2"
H="${DEPLOY_HOST:-ubuntu@150.158.186.157}"
K="${DEPLOY_KEY:-$HOME/.ssh/claude_srv_ed25519}"
OPT=(-o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=20 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -i "$K")
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir "$T/parts"

python3 - "$SRC" "$T/pack.txz" "$T/parts" <<'PY'
import hashlib, os, sys, tarfile
src, pack, parts = sys.argv[1:]
def plain(info):
    info.uid = info.gid = 0; info.uname = info.gname = ''; info.mtime = 0
    return info
# 按文件名排序，内容相近的能力档案和下载包挨在一起，压缩率更高
with tarfile.open(pack, 'w:xz', preset=6) as tar:
    for base, dirs, files in os.walk(src):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(base, name)
            tar.add(path, os.path.relpath(path, src), filter=plain)
data = open(pack, 'rb').read()
size = 512 * 1024
for i in range(0, len(data), size):
    open(os.path.join(parts, '%05d' % (i // size)), 'wb').write(data[i:i + size])
open(pack + '.sha', 'w').write(hashlib.sha256(data).hexdigest())
print('  打包 %.1f MB，%d 块' % (len(data) / 1e6, -(-len(data) // size)))
PY
SHA=$(cat "$T/pack.txz.sha")
TMP="k12-atlas-staging/.upload-${SHA:0:16}"     # 同一份内容重跑时接着传
ssh "${OPT[@]}" "$H" "mkdir -p ~/$TMP"

for round in 1 2 3 4 5 6; do
  ssh "${OPT[@]}" "$H" "cd ~/$TMP && find . -maxdepth 1 -name '[0-9]*' ! -name '*.t' -printf '%f %s\n'" > "$T/have" || { sleep 5; continue; }
  : > "$T/todo"
  for f in "$T"/parts/*; do
    n=$(basename "$f"); grep -qx "$n $(wc -c < "$f" | tr -d ' ')" "$T/have" || echo "$n" >> "$T/todo"
  done
  [ -s "$T/todo" ] || break
  echo "  第 $round 轮：待传 $(wc -l < "$T/todo" | tr -d ' ') 块"
  export T TMP H; export SSHOPT="${OPT[*]}"
  xargs -P 8 -I{} bash -c 'ssh $SSHOPT "$H" "cat > ~/$TMP/{}.t && mv ~/$TMP/{}.t ~/$TMP/{}" < "$T/parts/{}" 2>/dev/null || exit 1' < "$T/todo" 2>/dev/null || true   # 单块失败不要紧，下一轮补传
done
[ -s "$T/todo" ] && { echo "✗ 还有 $(wc -l < "$T/todo" | tr -d ' ') 块没传到，重跑会接着传"; exit 1; }

ssh "${OPT[@]}" "$H" "set -e
  cd ~/$TMP && cat [0-9]* > pack.txz && echo '$SHA  pack.txz' | sha256sum -c --quiet
  rm -rf ~/$DST.unpack && mkdir -p ~/$DST.unpack && tar -xJf pack.txz -C ~/$DST.unpack
  rm -rf ~/$DST && mv ~/$DST.unpack ~/$DST && rm -rf ~/$TMP"
echo "  已传到 ~/$DST"
