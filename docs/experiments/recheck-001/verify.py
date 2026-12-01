"""复算本批九类候选、分层抽样、源卷摘要、逐条结论及用量。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from sample import ROOT, build, jsontext, rows

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data.encode()).hexdigest()


def verify():
    packets, manifest, counts = build(ROOT)
    proof = json.loads((HERE/'receipts.json').read_text())
    reviews = rows(ROOT/'atlas/quality/reviews/codex-recheck.jsonl')
    assert counts == proof['counts']
    assert len(reviews) == len(manifest) == 300
    by_id = {(r['kind'], r['id']): r for r in reviews}
    assert len(by_id) == len(reviews) and len(packets) == 25
    totals, verdicts = Counter(), Counter()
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
            answers.append({'qid': q['qid'], 'verdict': r['verdict'], 'problems': issues, 'suggest': suggest})
        assert sha(json.dumps(answers, ensure_ascii=False, sort_keys=True) + '\n') == receipt['answersSha256']
        totals.update(receipt['usage'])
    sessions = {r['threadIdSha256'] for r in proof['shards'].values()}
    assert len(sessions) == 25 and all(len(s) == 64 and all(c in '0123456789abcdef' for c in s) for s in sessions)
    assert dict(totals) == proof['totals']
    print('九类入样与源卷通过，300 个有效复核结论，25 个计量回执。')
    print(dict(verdicts))
    print(dict(totals))


if __name__ == '__main__':
    verify()
