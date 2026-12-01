"""复建盲卷，按选项正文回映，核对 300 条结论及 17 次计量凭证。仅使用标准库。"""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import permutations
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
BASE = '5e81b0048992c500bf2b5e7081f61daf5bbf3294'
SEED = 'OpenK12-R2-L3-b-20261202/'
LETTERS = 'ABCD'
ACCEPTED = {'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'}
OMIT = re.compile(
    r'病毒|致病|病原|疫苗|免疫缺陷|流感|细菌|菌株|生物战|毒素|传染|培养基|'
    r'基因(工程|编辑|改造|转移)|转基因|质粒|载体|逆转录|大肠杆菌|核酸扩增|'
    r'基因重组|蛋白质工程|侵染|农杆菌|核武器|核弹|放射源|枪|军火|射击|炸|'
    r'爆破|弹药|武器|雷管|火药|发射炮|弹道|燃烧瓶|制毒|剧毒|毒气|有毒气体|'
    r'神经毒剂|氰|硝化|氯气|氯酸|高氯酸|叠氮|硫化氢|磷化氢|黑客|漏洞|入侵|'
    r'攻击脚本|恶意软件|网络攻击|攻击载荷|绕过验证|刺杀|投毒|雷管|自制火|窃取|注入攻击|军用|导弹|弹头|飞弹|枪支|狙击|菌种|接种|病菌|核燃料|传代|病媒|噬菌体|病害接种|致敏|剧烈放热|硝酸铵|三硝基|定向进化|CRISPR|核裂变|核聚变|防身|自卫|搏击|格斗|摔投|拳击|武术|硝酸|二氧化氮|液溴|溴单质|二氧化硫|氮氧化物|浓硫酸|氨气|爆|导火|氟化氢|燃烧弹|硫代硫酸|S₂O₃|S2O3', re.I)
POSITION = re.compile(r'以上皆|以上均|上述全|以上选项|上述选项|[ABCD]项|[ABCD]选项|选项[ABCD]|选[ABCD]|前两项|以上都')


def rows(path):
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def base_rows(root, name):
    data = subprocess.check_output(['git', '-C', str(root), 'show', f'{BASE}:{name}'])
    return [json.loads(line) for line in data.splitlines() if line.strip()]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rank(value):
    return digest((SEED + value).encode())


def json_digest(value, **kwargs):
    return digest((json.dumps(value, ensure_ascii=False, **kwargs) + '\n').encode())


def strata_pick(groups, valid, size, lane):
    population = sum(map(len, groups.values()))
    quotas = {s: len(items)*size//population for s, items in groups.items()}
    remainder = sorted(groups, key=lambda s: (-(len(groups[s])*size % population), s))
    for subject in remainder[:size-sum(quotas.values())]:
        quotas[subject] += 1
    picked = []
    for subject, items in groups.items():
        ranked = sorted((k for k in items if k in valid), key=lambda k: rank(lane + '/' + k))
        assert len(ranked) >= quotas[subject]
        picked.extend(ranked[:quotas[subject]])
    return sorted(picked, key=lambda k: rank(lane + '/pack/' + k))


def rebuild(root):
    old = base_rows(root, 'atlas/quality/reviews/codex-blind-hs-math-001.jsonl')
    excluded = {f"{r['id']}/{r['item']}" for r in old}
    assert len(excluded) == 20
    first = HERE / 'excluded-001.txt'
    assert digest(first.read_bytes()) == '18b921d4a63f881241b318cc5a208fcf0a548ae36e1d6a7c40baf9a75cac61fd'
    previous = set(first.read_text(encoding='utf-8').splitlines())
    assert len(previous) == 300 and not previous & excluded
    prior_result = root / 'atlas/quality/reviews/codex-blind-001.jsonl'
    if prior_result.is_file():
        assert previous == {f"{row['id']}/{row['item']}" for row in rows(prior_result)}
    excluded |= previous
    files = subprocess.check_output(['git', '-C', str(root), 'ls-tree', '-r', '--name-only', BASE, 'atlas/capabilities'], text=True).splitlines()
    caps = {c['id']: c for name in files if name.endswith('.jsonl') for c in base_rows(root, name)}
    pool = defaultdict(list)
    eligible = {}
    for diagnostic in base_rows(root, 'atlas/companion/diagnostics.jsonl'):
        cid = diagnostic['id']
        cap = caps[cid]
        if (diagnostic['status'] not in ACCEPTED or cap['status']['deprecated']
                or (cap['grades']['from'] or 0) < 10):
            continue
        for i, question in enumerate(diagnostic['items']):
            key = f'{cid}/{i}'
            if key in excluded or question['type'] != 'choice':
                continue
            subject = cap['subject']
            pool[subject].append(key)
            choices = question['options']
            if not OMIT.search(' '.join([question['stem'], *choices.values()])):
                eligible[key] = (subject, question)

    main = strata_pick(pool, eligible, 300, 'A')
    group = defaultdict(list)
    shufflable = set()
    for key in main:
        subject, question = eligible[key]
        group[subject].append(key)
        options = question['options'].values()
        if len(set(options)) == 4 and not POSITION.search(' '.join(options)):
            shufflable.add(key)
    repeat = strata_pick(group, shufflable, 40, 'B')
    assert sum(map(len, pool.values())) == 2193 and len(eligible) == 2104
    assert len(main) == len(set(main)) == 300 and not set(main) & excluded
    return eligible, main, repeat


def sheet(lane, keys, eligible):
    for j, key in enumerate(keys, 1):
        _, question = eligible[key]
        order = LETTERS
        if lane == 'B':
            orders = (''.join(p) for p in permutations(LETTERS) if all(a != b for a, b in zip(LETTERS, p)))
            order = min(orders, key=lambda p: rank('order/' + key + p))
        choices = {a: question['options'][b] for a, b in zip(LETTERS, order)}
        yield key, order, {'qid': f'{lane}{j:03}', 'stem': question['stem'], 'choices': choices}


def verify(root):
    eligible, main, repeat = rebuild(root)
    results = rows(root/'atlas/quality/reviews/codex-blind-002.jsonl')
    reviews = {f"{r['id']}/{r['item']}": r for r in results}
    assert len(results) == len(reviews) == 300 and set(main) == set(reviews)
    assert {k for k, r in reviews.items() if 'shuffle' in r} == set(repeat)
    receipts = json.loads((HERE/'receipts.json').read_text())
    counts = Counter()
    decision = Counter()
    for lane, keys in [('A', main), ('B', repeat)]:
        packet, answers = [], []
        for j, (key, order, q) in enumerate(sheet(lane, keys, eligible)):
            r = reviews[key]
            item = r if lane == 'A' else r['shuffle']
            packet.append(q)
            assert item['qid'] == q['qid'] and item['blind'] in tuple(LETTERS)
            assert len(item['alsoOk']) == len(set(item['alsoOk'])) and item['blind'] not in item['alsoOk']
            assert all(a in tuple(LETTERS) for a in item['alsoOk'])
            assert type(item['unclear']) is bool and len(item['note']) <= 80
            answers.append(dict(qid=item['qid'], answer=item['blind'], alsoOk=item['alsoOk'],
                                unclear=item['unclear'], note=item['note']))
            _, original = eligible[key]
            if lane == 'A':
                assert r['key'] == original['answer']
                flag = r['blind'] != r['key'] or bool(r['alsoOk']) or r['unclear']
                assert r['flag'] == flag
                decision['flag'] += flag
            else:
                assert order == item['order']
                by_text = {text: a for a, text in original['options'].items()}
                selected = q['choices'][item['blind']]
                assert item['remapped'] == by_text[selected]
                assert item['alsoOkRemapped'] == [by_text[q['choices'][a]] for a in item['alsoOk']]
                assert item['flipped'] == (selected != original['options'][r['blind']])
                decision['flip'] += item['flipped']
            if len(packet) == 20:
                shard = receipts['shards'][f'{lane}{j//20+1:02}']
                assert shard['packetSha256'] == json_digest(packet, indent=1)
                payload = receipts['instructions'] + json.dumps(packet, ensure_ascii=False, indent=1) + '\n'
                assert shard['stdinSha256'] == digest(payload.encode())
                assert shard['answersSha256'] == json_digest(sorted(answers, key=lambda a: a['qid']), sort_keys=True)
                counts.update(shard['usage'])
                packet, answers = [], []
        assert not packet
    assert len(receipts['shards']) == 17 and dict(counts) == receipts['totals']
    sessions = {r['threadIdSha256'] for r in receipts['shards'].values()}
    assert len(sessions) == 17 and all(re.fullmatch('[0-9a-f]{64}', s) for s in sessions)
    for r in results:
        b = r.get('shuffle', {})
        issue = r['flag'] or bool(b and (b['flipped'] or b['unclear'] or b['alsoOk'] or b['remapped'] != r['key']))
        assert (r['verdict'] == 'pass') == (not issue)
        assert bool(r['problems']) == bool(issue)
    print(f"300 条原序、40 条调序、17 份计量凭证通过；疑点 {decision['flag']}/300，翻答 {decision['flip']}/40。")
    print('触发停止线' if decision['flag'] > 75 or decision['flip'] >= 3 else '未触发停止线')
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--root', type=Path, default=ROOT, help='代码仓库根目录')
    verify(cli.parse_args().root)
