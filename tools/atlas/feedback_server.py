#!/usr/bin/env python3
"""feedback_server.py — 能力档案页「这一条有问题」的收集服务（只用标准库）。

  POST /atlas-feedback/          收一条反馈，追加写入一行 JSON
       JSON：{"id","type","text","contact"}；也接受普通表单提交（没有脚本时）
  GET  /atlas-feedback/health    健康检查

约束：
  - 只监听 127.0.0.1，由 nginx 的 /atlas-feedback/ 反代过来（限流、包体上限在 nginx 那边也有一道）；
  - 单条请求体不超过 4 KB，说明不超过 1000 字，联系方式不超过 100 字；
  - 不记录 IP、不记录浏览器信息，只存：时间、反馈编号、能力点编号、问题类型、说明、联系方式（选填）；
  - 数据文件超过 20 MB 就不再写入（防止被灌满磁盘）。

线上：systemd 服务 k12-atlas-feedback（deploy/chaoneng/k12-atlas-feedback.service），
写入 /var/lib/k12-atlas/feedback.jsonl。导出复盘用 tools/atlas/export_feedback.py。

用法：python3 feedback_server.py [--host 127.0.0.1] [--port 28741] [--out feedback.jsonl] [--pages 站点目录]
  --pages 给出时，只接收在该目录下有页面的能力点编号。
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

PREFIX = '/atlas-feedback'
MAX_BODY = 4096
MAX_TEXT = 1000
MAX_CONTACT = 100
MAX_FILE = 20 * 1024 * 1024
TYPES = {'grade': '年级不对', 'statement': '说法不准', 'prerequisite': '前置不对',
         'evidence': '证据不对', 'other': '其他'}
ID_RE = re.compile(r'^ca_[A-Za-z0-9]{6,16}$')
CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

CONF = {'out': 'feedback.jsonl', 'pages': None}
LOCK = threading.Lock()


def clean(v, limit):
    if isinstance(v, list):
        v = v[0] if v else ''
    if not isinstance(v, str):
        v = '' if v is None else str(v)
    v = CTRL.sub('', v).replace('\r\n', '\n').strip()
    return v, len(v) <= limit


def validate(data):
    """返回 (记录, None) 或 (None, 出错说明)。"""
    if not isinstance(data, dict):
        return None, '格式不对'
    hp, _ = clean(data.get('website'), 200)
    if hp:  # 机器人才会填的隐藏栏
        return None, '格式不对'
    cid, _ = clean(data.get('id'), 32)
    if not ID_RE.match(cid):
        return None, '能力点编号不对'
    if CONF['pages'] and not os.path.isfile(os.path.join(CONF['pages'], cid, 'index.html')):
        return None, '没有这个能力点'
    typ, _ = clean(data.get('type'), 32)
    if typ not in TYPES:
        return None, '请选一个问题类型'
    text, ok = clean(data.get('text'), MAX_TEXT)
    if not text:
        return None, '请写一句说明'
    if not ok:
        return None, '说明最多 %d 字' % MAX_TEXT
    contact, ok = clean(data.get('contact'), MAX_CONTACT)
    if not ok:
        return None, '联系方式最多 %d 字' % MAX_CONTACT
    rec = {'fid': secrets.token_hex(6),
           'ts': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'id': cid, 'type': typ, 'text': text}
    if contact:
        rec['contact'] = contact
    return rec, None


def append(rec):
    line = (json.dumps(rec, ensure_ascii=False) + '\n').encode('utf-8')
    with LOCK:
        try:
            if os.path.getsize(CONF['out']) + len(line) > MAX_FILE:
                return False
        except OSError:
            pass
        fd = os.open(CONF['out'], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            os.write(fd, line)
            os.fsync(fd)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    return True


THANKS = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
          '<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title>'
          '<style>body{margin:0;background:#faf8f4;color:#1d1d1f;font:17px/1.8 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}'
          'main{max-width:560px;margin:15vh auto;padding:0 20px}a{color:#c2410c}</style></head>'
          '<body><main><h1>%s</h1><p>%s</p><p><a href="%s">返回能力点页面</a></p></main></body></html>')


class Handler(BaseHTTPRequestHandler):
    server_version = 'k12-atlas-feedback'
    sys_version = ''
    timeout = 10

    def log_message(self, fmt, *args):  # 不打印客户端地址
        sys.stderr.write('%s %s\n' % (self.log_date_time_string(), fmt % args))

    def log_request(self, code='-', size='-'):
        self.log_message('"%s %s" %s', self.command, self.path.split('?')[0], code)

    def _send(self, code, body, ctype):
        b = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(b)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False), 'application/json; charset=utf-8')

    def _reply(self, code, ok, msg, wants_html, cid=''):
        if not wants_html:
            return self._json(code, {'ok': True, 'fid': msg} if ok else {'ok': False, 'error': msg})
        back = '/atlas/%s/' % cid if ID_RE.match(cid or '') else '/atlas/'
        if ok:
            page = THANKS % ('收到了', '收到了，谢谢！', '我们会在复盘时逐条看。', back)
        else:
            page = THANKS % ('没有提交成功', '没有提交成功', msg, back)
        self._send(code, page, 'text/html; charset=utf-8')

    def do_GET(self):
        p = self.path.split('?')[0]
        if p in (PREFIX + '/health', PREFIX + '/health/'):
            return self._json(200, {'ok': True})
        self._json(405, {'ok': False, 'error': '只接受提交'})

    def do_POST(self):
        p = self.path.split('?')[0]
        if p not in (PREFIX, PREFIX + '/'):
            return self._json(404, {'ok': False, 'error': '没有这个地址'})
        ctype = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        wants_html = ctype == 'application/x-www-form-urlencoded' and \
            'application/json' not in (self.headers.get('Accept') or '')
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self.close_connection = True
            return self._reply(413, False, '内容太长了', wants_html)
        raw = self.rfile.read(n) if n else b''
        try:
            text = raw.decode('utf-8')
            if ctype == 'application/json':
                data = json.loads(text or '{}')
            elif ctype == 'application/x-www-form-urlencoded':
                data = {k: v[0] for k, v in parse_qs(text, keep_blank_values=True).items()}
            else:
                return self._reply(415, False, '格式不对', wants_html)
        except (UnicodeDecodeError, ValueError):
            return self._reply(400, False, '格式不对', wants_html)
        rec, err = validate(data)
        cid = data.get('id') if isinstance(data, dict) and isinstance(data.get('id'), str) else ''
        if err:
            return self._reply(400, False, err, wants_html, cid)
        try:
            ok = append(rec)
        except OSError as ex:
            self.log_message('写入失败：%s', ex)
            return self._reply(500, False, '服务器暂时写不进去，请稍后再试', wants_html, cid)
        if not ok:
            return self._reply(503, False, '暂时收不了新的反馈，请用 GitHub 链接', wants_html, cid)
        self.log_message('收到反馈 %s → %s', rec['fid'], rec['id'])
        self._reply(200, True, rec['fid'], wants_html, cid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=28741)
    ap.add_argument('--out', default='feedback.jsonl')
    ap.add_argument('--pages', default=None)
    a = ap.parse_args()
    if a.host not in ('127.0.0.1', '::1', 'localhost'):
        sys.exit('只允许监听本机地址')
    CONF['out'] = os.path.abspath(a.out)
    CONF['pages'] = a.pages
    d = os.path.dirname(CONF['out'])
    if d:
        os.makedirs(d, exist_ok=True)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    sys.stderr.write('k12-atlas-feedback 监听 %s:%d → %s\n' % (a.host, a.port, CONF['out']))
    sys.stderr.flush()
    srv.serve_forever()


if __name__ == '__main__':
    main()
