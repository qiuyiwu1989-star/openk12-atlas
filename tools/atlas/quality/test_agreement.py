#!/usr/bin/env python3
"""用 testdata/ 里手工构造的假结果检验 agreement.py。预期数字是手算的，见下面注释。

    python3 tools/atlas/quality/test_agreement.py

构造：
  关系 25 题，R25 负责人没做（不计）→ 计 24 题。AI 缺 R15（算不一致）；
  R03 成立→过强、R07 不成立→成立、R11 过强→不成立 不一致 → 三分类 20/24。
  宽口径：R11 两边都不是「成立」算一致 → 21/24。R01-R12 是必须先会（9/12），R13-R24 最好先会（11/12）。
  能力点 25 题，C02、C09、C17、C23 不一致 → 21/25。全部 41/49。
  方面：C09 负责人说有问题但没勾方面，不比 → 24 题；年级错 C17 → 23/24；说法错 C02、C23、C25 → 21/24；证据错 C10 → 23/24。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from agreement import wilson  # noqa: E402

T = os.path.join(HERE, 'testdata')


def close(a, b, eps=5e-4):
    return abs(a - b) < eps


# Wilson 下限：40/50 的教科书值 0.6696；50 条要 46 条一致才过 80%
assert close(wilson(40, 50)[0], 0.6696), wilson(40, 50)
assert wilson(46, 50)[0] >= 0.80 > wilson(45, 50)[0]
assert wilson(0, 0) == (0.0, 1.0)

with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, 'r.json')
    p = subprocess.run([sys.executable, os.path.join(HERE, 'agreement.py'), '--gold', os.path.join(T, 'fake-gold-answers.json'),
                        '--ai', os.path.join(T, 'fake-ai-review.jsonl'), '--sample', os.path.join(T, 'fake-sample.json'),
                        '--out', out], capture_output=True, text=True)
    print(p.stdout)
    assert p.returncode == 2, (p.returncode, p.stderr)     # 41/49 下限约 70%，不过闸
    r = json.load(open(out, encoding='utf-8'))

got = {x['类别']: (x['一致'], x['总数']) for x in r['rows']}
want = {
    '全部': (41, 49), '关系（三分类）': (20, 24), '关系（宽口径：成立 vs 不成立）': (21, 24),
    '关系·必须先会': (9, 12), '关系·最好先会': (11, 12), '能力点（有没有问题）': (21, 25),
    '分层·测试·硬': (9, 12), '分层·测试·软': (11, 12), '分层·测试·能力点': (21, 25),
    '能力点·年级': (23, 24), '能力点·说法': (21, 24), '能力点·证据': (23, 24),
}
for k, v in want.items():
    assert got.get(k) == v, (k, got.get(k), v)
assert r['aiMissing'] == ['R15']
assert close(r['gate']['lower95'], wilson(41, 49)[0]) and not r['gate']['pass']
assert sorted(x['qid'] for x in r['disagreements']) == ['C02', 'C09', 'C17', 'C23', 'R03', 'R07', 'R11', 'R15']
print('agreement.py 测试通过：%d 项数字全部对上' % len(want))
