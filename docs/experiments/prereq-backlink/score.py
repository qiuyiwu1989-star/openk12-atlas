"""Score separately collected blinded judgments against the source mapping."""
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rows(filename):
    return [json.loads(s) for s in (ROOT / filename).read_text(encoding='utf-8').splitlines() if s.strip()]


def signature(record, key):
    causes = record['causes']
    if not causes:
        raise ValueError(f"{key['case']} 没有错因")
    selected = set()
    for cause in causes:
        if not cause['why'].strip():
            raise ValueError(f"{key['case']} 缺解释")
        choice = cause['prior']
        if choice is not None and choice not in key['candidates']:
            raise ValueError(f"{key['case']} 候选无效：{choice}")
        selected.add(key['candidates'][choice] if choice is not None else None)
    return selected


def category(values):
    if values == {None}:
        return '无'
    return '唯一' if len(values) == 1 else '多种可能'


def evaluate():
    keys = rows('key.jsonl')
    inputs = [rows('judgment-a.jsonl'), rows('judgment-b.jsonl')]
    expected = {k['case'] for k in keys}
    assert len(keys) == len(expected) == 80
    for batch in inputs:
        assert len(batch) == 80 and {r['case'] for r in batch} == expected
    a, b = [{r['case']:r for r in batch} for batch in inputs]
    details = []
    for key in keys:
        code = key['case']
        x, y = signature(a[code], key), signature(b[code], key)
        dx, dy = category(x), category(y)
        row = dict(case=code, group=key['group'], subject=key['subject'],
                   kindA=dx, kindB=dy, agree=x==y, sameKind=dx==dy)
        if key['group']=='labeled':
            ref={key['annotated']}
            row.update(hitA=x==ref, hitB=y==ref, hitBoth=x==y==ref,
                       relaxedA=x-{None}==ref, relaxedB=y-{None}==ref,
                       relaxedBoth=x-{None}==y-{None}==ref,
                       containsA=key['annotated'] in x, containsB=key['annotated'] in y,
                       containsBoth=key['annotated'] in x and key['annotated'] in y)
        details.append(row)
    return details


def counts(rows):
    result = collections.Counter()
    for r in rows:
        result['total'] += 1
        for k in ('agree', 'sameKind', 'hitA', 'hitB', 'hitBoth', 'relaxedA', 'relaxedB',
                  'relaxedBoth', 'containsA', 'containsB', 'containsBoth'):
            result[k] += int(r.get(k,False))
        result['labeled'] += int(r['group']=='labeled')
        result['uniqueA'] += int(r['kindA']=='唯一')
        result['uniqueB'] += int(r['kindB']=='唯一')
    return dict(result)


def main():
    data = evaluate()
    summary = counts(data)
    print('合计', json.dumps(summary, ensure_ascii=False))
    for k in ('group', 'subject'):
        for value in sorted({r[k] for r in data}):
            print(value,json.dumps(counts([r for r in data if r[k]==value]),ensure_ascii=False))
    if summary['agree'] < 56:
        print('模型一致率低于 70%，停止放量，等待独立教师复核。')
    elif summary['hitBoth'] >= 48:
        print('通过模型一致率门槛，达到保留单一路线的模型判据。')
    elif summary['hitBoth'] >= 36:
        print('通过模型一致率门槛，分学科复查可能原因。')
    else:
        print('通过模型一致率门槛，唯一复现低于 60%，提交变更建议供裁决。')


if __name__=='__main__':
    main()
