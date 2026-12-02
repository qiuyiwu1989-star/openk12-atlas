"""Recreate the blinded sample from the Atlas inputs at the recorded revision."""
import collections
import hashlib
import json
import random
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = '5e81b0048992c500bf2b5e7081f61daf5bbf3294'
SEED = 'OpenK12-R2-backlink-20261201-v1'
READY = {'AI 共创版·已交叉审定', 'AI 共创版·已按审定修订'}
# Limit this classroom pilot to ordinary, non-sensitive examples. Check both the question
# and the prerequisite list actually displayed to readers. Counts are kept by stratum.
OUT_OF_SCOPE = re.compile('病原|病毒|传染|菌种|接种|培养菌|细菌培养|生物武器|毒素|基因工程|基因编辑|核武|武器|爆炸|爆破|炸药|枪械|制毒|毒气|入侵|渗透攻击|利用漏洞|木马|勒索软件|黑客攻击|攻击载荷')


def source_bytes(path):
    return subprocess.check_output(['git', '-C', str(REPO), 'show', BASE + ':atlas/' + path])


def read(path):
    return [json.loads(line) for line in source_bytes(path).splitlines() if line.strip()]


def write(filename, rows):
    (HERE / filename).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


def rng(label):
    return random.Random(SEED + '/' + label)


def alloc(counts, total):
    """Hamilton allocation, breaking equal remainders by subject name."""
    denom = sum(counts.values())
    quotas = {s: n * total // denom for s, n in counts.items()}
    order = sorted(counts, key=lambda s: (-(counts[s] * total % denom), s))
    for subject in order[:total - sum(quotas.values())]:
        quotas[subject] += 1
    return quotas


def run():
    files = json.loads(source_bytes('manifest.json'))['files']['capabilities']
    caps = {c['id']: c for path in sorted(files.values()) for c in read(path)}
    direct = collections.defaultdict(set)
    for edge in read('relations.jsonl'):
        direct[edge['to']].add(edge['from'])
    groups = collections.defaultdict(lambda: collections.defaultdict(list))
    counts = collections.Counter()
    for series, file in enumerate(('diagnostics.jsonl', 'diagnostics-2.jsonl'), 1):
        for record in read('companion/' + file):
            if record['status'] not in READY:
                continue
            cid = record['id']
            cap = caps[cid]
            for index, question in enumerate(record['items']):
                if question['type'] != 'choice':
                    continue
                for letter, d in sorted(question['distractors'].items()):
                    old = d.get('prereq')
                    group = 'labeled' if old else ('controlWithCandidates' if direct[cid] else 'controlWithoutCandidates')
                    counts[(series, group, 'raw')] += 1
                    prompt = dict(target=cap['statement'], stem=question['stem'],
                                  options=question['options'], chosen=letter)
                    if question.get('material'):
                        prompt['material'] = question['material']
                    pool = sorted(direct[cid])
                    source = f'{series}/{cid}/{index}/{letter}'
                    rng(source).shuffle(pool)
                    candidates = {f'P{i}': prior for i, prior in enumerate(pool, 1)}
                    prompt['prerequisites'] = {alias: caps[prior]['statement'] for alias, prior in candidates.items()}
                    if cap['status']['deprecated'] or OUT_OF_SCOPE.search(json.dumps(prompt, ensure_ascii=False)):
                        counts[(series, group, 'excluded')] += 1
                        continue
                    key = dict(subject=cap['subject'], series=series, id=cid, item=index, option=letter,
                               group=group, annotated=old, candidates=candidates)
                    groups[group][cap['subject']].append((source, prompt, key))
    sample = []
    for group, n in [('labeled', 60), ('controlWithCandidates', 10), ('controlWithoutCandidates', 10)]:
        subjects = groups[group]
        quotas = alloc({s:len(items) for s,items in subjects.items()}, n)
        for subject in sorted(subjects):
            rows = sorted(subjects[subject], key=lambda r: r[0])
            sample.extend(rng(group+'/'+subject).sample(rows, quotas[subject]))
    rng('mix').shuffle(sample)
    paper, key = [], []
    for n, (_, prompt, truth) in enumerate(sample, 1):
        code = f'Q{n:02}'
        paper.append(dict(case=code, **prompt))
        key.append(dict(case=code, **truth))
    write('blind.jsonl', paper)
    write('key.jsonl', key)
    # Keep a masked, mixed ten-case subset for the human reader. No existing records shown.
    teacher_cases = []
    for group,n in [('labeled',8),('controlWithCandidates',1),('controlWithoutCandidates',1)]:
        teacher_cases.extend(rng('teacher/'+group).sample([r['case'] for r in key if r['group']==group],n))
    write('teacher-10.jsonl',[r for r in paper if r['case'] in teacher_cases])
    print('Source counts (raw and excluded)', sorted(counts.items()))
    print('Unique target IDs',len({r['id'] for r in key}))
    print('Blind material SHA-256',hashlib.sha256((HERE/'blind.jsonl').read_bytes()).hexdigest())


if __name__ == '__main__':
    run()
