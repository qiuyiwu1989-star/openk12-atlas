#!/usr/bin/env python3
"""lanes.py — 给 MiMo 的批量任务排队，总并发不超过上限（11-29 实测：同时 27 个请求不被限流，30 个开始被拒）。

队列文件每行一个任务（# 开头是注释），每 30 秒重读一次，可以随时往里加：
    名字|并发|前置任务（逗号分隔，可空）|命令
并发可以写成「10-6」：最多 10，至少要有 6 个空位才开始（不写下限就是 3）。
命令里的 {C} 换成实际分到的并发数；命令写成 pid:12345 表示「已经在跑的进程」，只占并发、等它结束。
空闲并发不够时，至少有 3 个空位也会先开跑（并发按空位数给）。
状态写在 <队列文件>.state.json，每个任务的输出在 <日志目录>/<名字>.log。所有任务跑完就退出。

用法（在仓库根目录，先载入 ~/.config/openk12/review.env）：
    python3 tools/atlas/mimo/lanes.py 队列文件 日志目录 [--budget 27]
"""
import argparse
import json
import os
import subprocess
import time


def parse(path):
    jobs = []
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        name, lanes, after, cmd = line.split('|', 3)
        hi, _, lo = lanes.partition('-')
        jobs.append({'name': name.strip(), 'lanes': int(hi), 'min': int(lo) if lo else min(3, int(hi)), 'after': [x.strip() for x in after.split(',') if x.strip()],
                     'cmd': cmd.strip()})
    return jobs


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # 僵尸进程也算结束
        st = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
        return bool(st) and not st.startswith('Z')
    except OSError:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('queue')
    ap.add_argument('logdir')
    ap.add_argument('--budget', type=int, default=27)
    args = ap.parse_args()
    state_path = args.queue + '.state.json'
    state = json.load(open(state_path)) if os.path.exists(state_path) else {'done': [], 'running': {}}
    procs = {}
    while True:
        jobs = parse(args.queue)
        names = {j['name'] for j in jobs}
        for name, r in list(state['running'].items()):
            p = procs.get(name)
            finished = (p.poll() is not None) if p else not alive(r['pid'])
            if finished:
                state['done'].append(name)
                del state['running'][name]
                print('%s 结束 %s' % (time.strftime('%m-%d %H:%M'), name), flush=True)
        used = sum(r['lanes'] for r in state['running'].values())
        for j in jobs:
            if j['name'] in state['done'] or j['name'] in state['running']:
                continue
            if not all(a in state['done'] or a not in names for a in j['after']):
                continue
            free = args.budget - used
            if j['cmd'].startswith('pid:'):
                pid = int(j['cmd'][4:])
                state['running'][j['name']] = {'pid': pid, 'lanes': j['lanes'], 'at': time.strftime('%m-%d %H:%M')}
                used += j['lanes']
                continue
            if free < j['min']:
                continue
            c = min(j['lanes'], free)
            log = open(os.path.join(args.logdir, j['name'] + '.log'), 'a')
            p = subprocess.Popen(j['cmd'].replace('{C}', str(c)), shell=True, stdout=log, stderr=subprocess.STDOUT)
            procs[j['name']] = p
            state['running'][j['name']] = {'pid': p.pid, 'lanes': c, 'at': time.strftime('%m-%d %H:%M')}
            used += c
            print('%s 开始 %s（并发 %d，共 %d）' % (time.strftime('%m-%d %H:%M'), j['name'], c, used), flush=True)
        json.dump(state, open(state_path, 'w'), ensure_ascii=False, indent=1)
        if not state['running'] and all(j['name'] in state['done'] for j in jobs):
            print('全部跑完', flush=True)
            return
        time.sleep(30)


if __name__ == '__main__':
    main()
