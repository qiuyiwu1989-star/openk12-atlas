"""复算本批九类候选、分层抽样、源卷摘要、逐条结论及用量。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from sample import ROOT, build, jsontext, rows

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def verify(batch=1, breakdown=False):
    packets, manifest, counts = build(ROOT, batch)
    folder = HERE.parent / f'recheck-{batch:03}'
    proof = json.loads((folder/'receipts.json').read_text())
    reviews = rows(ROOT/'atlas/quality/reviews/codex-recheck.jsonl')
    assert counts == proof['counts']
    assert len(manifest) == 300
    by_id = {(r['kind'], r['id']): r for r in reviews}
    assert len(by_id) == len(reviews) and len(packets) == 25
    if batch == 2:
        _, first_manifest, _ = build(ROOT)
        first_ids = {m['id'] for m in first_manifest.values()}
        second_ids = {m['id'] for m in manifest.values()}
        assert len(second_ids) == 300 and not first_ids.intersection(second_ids)
        assert len(reviews) >= 600
    totals, verdicts, revised = Counter(), Counter(), set()
    for name, packet in packets.items():
        receipt = proof['shards'][name]
        assert receipt['completedTurns'] == 1 and len(packet) == 12
        assert sha(proof['instructions'] + jsontext(packet)) == receipt['stdinSha256']
        answers = []
        for q in packet:
            ident = manifest[q['qid']]
            r = by_id[(ident['kind'], ident['id'])]
            assert r['reviewedBy'] == 'codex-cli' and r['verdict'] in {'pass', 'revise'}
            issues, suggest = r['problems'], r['suggest']
            assert isinstance(issues, list) and isinstance(suggest, str)
            if r['verdict'] == 'revise':
                assert 1 <= len(issues) <= 3 and all(0 < len(x.strip()) <= 40 for x in issues)
                assert 0 < len(suggest.strip()) <= 80
            else:
                assert not issues and not suggest
            verdicts[r['verdict']] += 1
            answer = {'qid': q['qid'], 'verdict': r['verdict'], 'problems': issues, 'suggest': suggest}
            if batch == 2:
                fields = proof['fields'].get(q['qid'], [])
                assert len(fields) == len(set(fields)) and set(fields) <= set(q['可标字段'])
                assert bool(fields) == (r['verdict'] == 'revise')
                if fields:
                    revised.add(q['qid'])
                answer['fields'] = fields
            answers.append(answer)
        assert sha(json.dumps(answers, ensure_ascii=False, sort_keys=True) + '\n') == receipt['answersSha256']
        totals.update(receipt['usage'])
    sessions = {r['threadIdSha256'] for r in proof['shards'].values()}
    assert len(sessions) == 25 and all(len(s) == 64 and all(c in '0123456789abcdef' for c in s) for s in sessions)
    assert dict(totals) == proof['totals']
    if batch == 2:
        assert revised == set(proof['fields'])
    print('九类入样与源卷通过，300 个有效复核结论，25 个计量回执。')
    print(dict(verdicts))
    print(dict(totals))
    if breakdown:
        caps = {r['id']: r['subject'] for path in (ROOT/'atlas/capabilities').glob('*.jsonl') for r in rows(path)}
        lessons = {r['lesson']: r['subject'] for r in rows(ROOT/'atlas/mappings/lesson-capabilities.jsonl')}
        subjects, source_fields = Counter(), Counter()
        for qid, ident in manifest.items():
            record = by_id[(ident['kind'], ident['id'])]
            subject = (lessons if ident['kind'] == 'lessons' else caps)[ident['id']]
            subjects[subject, record['verdict']] += 1
            for field in proof.get('fields', {}).get(qid, []):
                source_fields[ident['kind'], field] += 1
        print('学科\t入样\trevise')
        for subject in sorted({s for s, _ in subjects}):
            count = subjects[subject, 'revise']
            print(subject, subjects[subject, 'pass'] + count, count, sep='\t')
        if source_fields:
            print('类别\t源字段\trevise 记录数')
            for (kind, field), count in sorted(source_fields.items()):
                print(kind, field, count, sep='\t')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=int, choices=(1, 2), default=1)
    parser.add_argument('--breakdown', action='store_true', help='输出按学科的计数，以及第二批的字段计数')
    args = parser.parse_args()
    verify(args.batch, args.breakdown)
