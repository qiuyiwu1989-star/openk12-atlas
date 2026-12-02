"""复建 K3 首批抽样和待审卷。默认写入明确指定的空目录，使用标准库。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
SEED = 'OpenK12-R2-K3-20261202/'
FILES = {
    'rubric': 'rubrics/*.jsonl', 'samples': 'samples/anchors.jsonl', 'lessons': 'mappings/lesson-capabilities.jsonl',
    'probes': 'companion/probes.jsonl', 'en': 'i18n/en.jsonl', 'diag': 'companion/diagnostics.jsonl',
    'diag2': 'companion/diagnostics-2.jsonl', 'search': 'i18n/search-terms.jsonl', 'dev': 'mappings/development-mimo.jsonl'
}
SKIP = {'status', 'draftedBy', 'reviewedBy', 'reviewNote', 'id', 'lesson', 'candidates', 'basis', 'recheck'}
LEVELS = ('第1级正在形成指已经开始做、仍缺关键一步，第2级基本达到指达到课标要求，第3级熟练运用可以说理由、'
          '迁移到新情境。第3级说明理由或迁移是规定。')
RULES = {
    'rubric': LEVELS + '每级一句可观察表现，带一个例子即可；例子无需覆盖全部能力。',
    'samples': LEVELS + '第1级作答故意有错或不完整是设计要求。学生口吻不必规范。',
    'diag': '选择题有唯一正确选项，错项对应常见卡点；任务题有观察要点和卡住信号。',
    'diag2': '第二套只出一道。选择题须有唯一答案和各错项卡点；任务题须有观察要点和卡住信号。对照第一套，应换情境或考法，不能只改名字或数字。',
    'probes': '3个追问循序渐进，第3个要求解释是规定。ifStuck 给更基础的提示。',
    'en': '检查英文忠实、准确、完整。Can 开头是规定。',
    'lessons': 'main 是本课核心内容，part 为部分涉及。核对课名、单元、知识点与能力点。仅凭目录无法判断的细节不得推作错误。',
    'search': '查有无错学科、明显误导或编造的别称。允许教学叫法、关键词、口语、别称和相关内容；外语学科可含外语表达。'
              '已有校验接受3至6种说法，措辞偏好和仅缺一种表达形式不构成实质错误。',
    'dev': '0至3项互异的词表编号，每项理由对准该学习任务的一个具体步骤，至多40字。简单回忆可空。'
           '只能描述任务要求，不评价孩子。'
}
OMIT = re.compile(
    r'病毒|致病|病原|疫苗|免疫缺陷|流感|细菌|菌株|生物战|毒素|传染|培养基|微生物培养|'
    r'基因(工程|编辑|改造|转移)|转基因|质粒|逆转录|大肠杆菌|核酸扩增|基因重组|蛋白质工程|侵染|农杆菌|'
    r'核武器|核弹|放射源|枪|军火|射击|炸|爆破|弹药|武器|雷管|火药|炮弹|弹道|燃烧瓶|'
    r'制毒|剧毒|毒气|有毒气体|神经毒剂|氰|硝化|氯气|氯酸|叠氮|硫化氢|磷化氢|'
    r'黑客|漏洞|入侵|攻击脚本|恶意软件|网络攻击|攻击载荷|绕过验证|'
    r'pathogen|vir(us|al)|bacteri|toxin|gene edit|plasmid|weapon|explosive|rifle|firearm|'
    r'malware|vulnerabilit|penetration test', re.I)
TARGET_FIELDS = {
    'diag': ('items.stem','items.options','items.answer','items.distractors','items.lookFor','items.stuck'),
    'diag2': ('items.stem','items.options','items.answer','items.distractors','items.lookFor','items.stuck'),
    'en': ('statementEn','subjectEn'), 'lessons': ('kind','knowledge','caps'),
    'probes': ('probes','ifStuck'), 'samples': ('task','answers.answer','answers.why'),
    'search': ('terms',), 'rubric': ('levels','pitfalls'), 'dev': ('demands',)
}
REVISED = 'AI 共创版·已按审定修订'


def rows(path):
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def jsontext(value):
    return json.dumps(value, ensure_ascii=False, indent=1) + '\n'


def rank(value, seed=SEED):
    return hashlib.sha256((seed + value).encode()).hexdigest()


def clean(row):
    return {k: v for k, v in row.items() if k not in SKIP}


def material(kind, r, caps, lessons, first, demands):
    if kind == 'lessons':
        book = lessons[r['lesson']]
        links = []
        for link in r.get('caps', []):
            cap = caps.get(link['id'])
            if cap:
                links.append({'fit': link.get('fit'), '能力点': cap['statement'], '学科': cap['subject'], '年级': cap['grades']})
        return {'教材': {k: book.get(k) for k in ('publisher','volume','unit','title')},
                '类型': r.get('kind'), '知识点': r.get('knowledge'), '能力点标注': links}

    cap = caps[r['id']]
    packet = {'能力点': cap['statement'], '学科': cap['subject'], '年级': cap['grades'],
              '课标原文': (cap['standard'].get('text') or '')[:400], '待审内容': clean(r)}
    if kind == 'diag2':
        packet['第一套对照'] = first.get(r['id'], {}).get('items', [])
    if kind == 'dev':
        packet['可选词表'] = {k: d['name'] for k, d in demands.items()}
        packet['所选词的定义'] = {d.get('demand'): demands.get(d.get('demand')) for d in r.get('demands', [])}
    return packet


def prepare(root, previous_ids=None):
    atlas = root/'atlas'
    caps = {r['id']: r for p in (atlas/'capabilities').glob('*.jsonl') for r in rows(p)}
    lessons = {r['id']: r for r in rows(atlas/'textbooks/lessons.jsonl')}
    first = {r['id']: r for r in rows(atlas/FILES['diag'])}
    demands = {r['id']: {'name': r['name'], 'describes': r['describes']}
               for r in json.loads((atlas/'frameworks/task-demands.json').read_text())['items'] if 'describes' in r}
    previous = {(r['kind'],r['id']) for r in rows(atlas/'quality/reviews/mimo-recheck.jsonl') if r['verdict'] != 'error'}
    pool = {k: {} for k in FILES}
    screened, post_plan, prior = Counter(), Counter(), Counter()
    seed = 'OpenK12-R2-K3-002-20261202/' if previous_ids is not None else SEED
    for kind, pattern in FILES.items():
        for path in sorted(atlas.glob(pattern)):
            for r in rows(path):
                cid = r['lesson'] if kind == 'lessons' else r['id']
                if r.get('status') != REVISED or r.get('reviewedBy') != 'claude' or 'recheck' in r or (kind,cid) in previous:
                    continue
                if kind == 'lessons':
                    if cid not in lessons:
                        continue
                elif cid not in caps or caps[cid]['status']['deprecated']:
                    continue
                # 首批复建 7,721 条计划队列。该基线多出的 1 条由 Codex 起草、Claude 修订。
                if (kind, cid) == ('diag2', 'ca_CAMjw9by'):
                    assert r.get('draftedBy') == 'codex-gpt-6'
                    post_plan[kind] += 1
                    continue
                if previous_ids is not None and cid in previous_ids:
                    prior[kind] += 1
                    continue
                assert cid not in pool[kind]
                package = material(kind, r, caps, lessons, first, demands)
                if OMIT.search(jsontext(package)):
                    screened[kind] += 1
                    package = None
                pool[kind][cid] = package

    small = {'rubric', 'dev'}
    quotas = {k: len(pool[k])-screened[k] for k in small}
    rest = 300-sum(quotas.values())
    large = sorted(set(FILES)-small)
    population = sum(len(pool[k]) for k in large)
    quotas.update({k: len(pool[k])*rest//population for k in large})
    order = sorted(large, key=lambda k: (-(len(pool[k])*rest % population), k))
    for k in order[:300-sum(quotas.values())]:
        quotas[k] += 1
    selected, counts, selected_ids = [], {}, set()
    for kind in sorted(pool):
        ranked = sorted((key for key, packet in pool[kind].items() if packet is not None
                         and (previous_ids is None or key not in selected_ids)),
                        key=lambda key: rank(kind+'/'+key, seed))
        assert len(ranked) >= quotas[kind]
        picked = ranked[:quotas[kind]]
        selected_ids.update(picked)
        counts[kind] = dict(current=len(pool[kind])+post_plan[kind], postPlan=post_plan[kind], eligible=len(pool[kind]), screened=screened[kind], selected=len(picked))
        if previous_ids is not None:
            counts[kind]['priorIdsRemoved'] = prior[kind]
            counts[kind]['current'] += prior[kind]
        selected.extend((kind,k,pool[kind][k]) for k in picked)
    assert len(selected) == 300 and sum(len(v) for v in pool.values()) + sum(prior.values()) == 7721, counts
    return selected, counts


def build(root, batch=1):
    if batch not in (1, 2):
        raise ValueError('批次须为 1 或 2')
    previous_ids = None
    if batch == 2:
        first, _ = prepare(root)
        previous_ids = {cid for _, cid, _ in first}
    selected, counts = prepare(root, previous_ids)
    if batch == 2:
        ids = {cid for _, cid, _ in selected}
        assert len(ids) == 300 and not ids.intersection(previous_ids)
    # Group by category so the grader receives only the relevant source conventions.
    records, manifest = {}, {}
    for j,(kind,cid,packet) in enumerate(selected,1):
        qid = f'R{j:03}'; name = f'K{(j-1)//12+1:02}'
        records.setdefault(name, []).append({'qid':qid,'kind':kind,'写法规定':RULES[kind],'材料':packet})
        if batch == 2:
            records[name][-1]['可标字段'] = list(TARGET_FIELDS[kind])
        manifest[qid] = {'kind':kind,'id':cid,'shard':name}
    return records, manifest, counts


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output',type=Path,help='新建的空输出目录')
    cli.add_argument('--root',type=Path,default=ROOT)
    cli.add_argument('--batch',type=int,choices=(1,2),default=1)
    args = cli.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    if any(args.output.iterdir()):
        cli.error('输出目录必须为空')
    packets, manifest, counts = build(args.root, args.batch)
    for name, packet in packets.items():
        (args.output/(name+'.json')).write_text(jsontext(packet))
    (args.output/'manifest.json').write_text(jsontext(manifest))
    (args.output/'counts.json').write_text(jsontext(counts))
    print(json.dumps(counts,ensure_ascii=False))
