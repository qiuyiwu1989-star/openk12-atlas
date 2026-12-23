#!/usr/bin/env python3
"""Rebuild the v1.12 → 2.0 candidate migration report using only versioned data."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / 'docs/releases/2.0-candidate'
BASE = '1.12'
BASE_COMMIT = 'b67b9b342fc3448dde76f18f9f7cd2cce9c1948a'
BASE_EDGE_TREE = '9512c97560a31d38700478e34e774a1a2898914b'
BASE_FINGERPRINT_SHA = '783d1b8d4e173958d46d3d14bb6706fb8887d579a03bb76e26865694a1e2aae0'
# The 1.x release fingerprints store only the number of edges. Pin the complete
# frozen edge files as well, so a substitution cannot masquerade as the baseline.
BASE_EDGES_SHA = 'a68877a86e8737866a39d922de250938cbc42f224cb9b2318eb6d0cb5e288862'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def files_digest(directory, paths):
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(directory).as_posix().encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def rows(path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def index_by(records, key):
    indexed = {}
    for record in records:
        identity = key(record)
        if identity in indexed:
            raise ValueError(f'重复编号或有向边 {identity!r}')
        indexed[identity] = record
    return indexed


def v1_cap(record):
    subject, page = record['site'].rsplit('#p', 1)
    return dict(subject=record['d'], sourceSubject=subject, sourcePage=page,
                statement=record['st'], grades=record['stage'], deprecated=bool(record['dep']))


def v2_cap(record):
    standard = record['standard']
    # The v1 fingerprint records source subject and page, without edition.
    doc = standard['doc']
    if '课程标准' in doc:
        subject = doc.split('课程标准', 1)[0].removeprefix('义务教育').removeprefix('普通高中')
    else:
        subject = record['subject']
    grades = record['grades']
    return dict(subject=record['subject'], sourceSubject=subject, sourcePage=str(standard['page']),
                statement=sha(record['statement'].encode())[:12], grades=f"G{grades['from']}-G{grades['to']}",
                deprecated=record['status']['deprecated'])


def comparable_edge(record, legacy):
    if legacy:
        return dict(strength=record['strength'], kind=record['type'], reason=record.get('reason'),
                    signal=record.get('failureSignature'))
    return {key: record.get(key) for key in ('strength', 'kind', 'reason', 'signal')}


def compare(old, new, identify, excluded=()):
    """List differences by identity even if total counts happen to be equal."""
    revised = []
    for identity in sorted(old.keys() & new.keys()):
        fields = sorted(key for key in old[identity] if key not in excluded and old[identity][key] != new[identity][key])
        if fields:
            revised.append({**identify(identity), 'fields': fields})
    return {
        'added': [identify(key) for key in sorted(new.keys() - old.keys())],
        'removed': [identify(key) for key in sorted(old.keys() - new.keys())],
        'revised': revised,
    }


def migration(old_caps, caps, old_edges, new_edges):
    current = {key: v2_cap(record) for key, record in caps.items()}
    # A record can be revised and newly deprecated in the same version.
    capabilities = compare(old_caps, current, lambda key: {'id': key}, excluded=('deprecated',))
    common = sorted(old_caps.keys() & current.keys())
    capabilities['newlyDeprecated'] = [key for key in common if not old_caps[key]['deprecated'] and current[key]['deprecated']]
    capabilities['reactivated'] = [key for key in common if old_caps[key]['deprecated'] and not current[key]['deprecated']]
    inventory = []
    for key in sorted(caps):
        status = caps[key]['status']
        if status['deprecated']:
            replacement = status['replacedBy']
            if replacement is not None and (replacement not in caps or current[replacement]['deprecated']):
                raise ValueError(f'{key} 指向无效替代 {replacement}')
            inventory.append({'id': key, 'replacementStatus': '无替代' if replacement is None else '有替代',
                              'replacedBy': replacement})
    capabilities['deprecatedInventory'] = inventory
    relations = compare(old_edges, new_edges, lambda pair: {'from': pair[0], 'to': pair[1]})
    return capabilities, relations


def build(root):
    atlas = root / 'atlas'
    manifest = json.loads((atlas / 'manifest.json').read_text(encoding='utf-8'))
    base_path = root / 'releases' / f'{BASE}.json'
    legacy_files = sorted((root / 'edges').glob('*.jsonl'))
    if sha(base_path.read_bytes()) != BASE_FINGERPRINT_SHA or files_digest(root / 'edges', legacy_files) != BASE_EDGES_SHA:
        raise ValueError('1.12 的能力指纹或冻结关系文件与已核验的快照不一致')
    baseline = json.loads(base_path.read_text(encoding='utf-8'))
    old_caps = {key: v1_cap(record) for key, record in baseline['anchors'].items()}
    files = [atlas / filename for filename in manifest['files']['capabilities'].values()]
    caps = index_by((row for path in files for row in rows(path)), lambda row: row['id'])
    legacy = index_by((row for path in legacy_files for row in rows(path)), lambda row: (row['prerequisiteId'], row['anchorId']))
    new = index_by(rows(atlas / 'relations.jsonl'), lambda row: (row['from'], row['to']))
    old_edges = {key: comparable_edge(row, True) for key, row in legacy.items()}
    new_edges = {key: comparable_edge(row, False) for key, row in new.items()}
    capabilities, relations = migration(old_caps, caps, old_edges, new_edges)
    inventory = capabilities['deprecatedInventory']
    if (len(old_caps), len(old_edges)) != (baseline['counts']['anchors'], baseline['counts']['edges']):
        raise ValueError('冻结记录数与 1.12 指纹不一致')
    if (len(caps), len(new), len(inventory)) != (manifest['capabilities']['total'], manifest['relations']['total'], manifest['capabilities']['deprecated']):
        raise ValueError('候选数据与 atlas 清单不一致')
    summary = {group: {key: len(values) for key, values in changes.items()}
               for group, changes in [('capabilities', capabilities), ('relations', relations)]}
    summary['withoutReplacement'] = sum(item['replacedBy'] is None for item in inventory)
    return {
        'formatVersion': 1,
        'baseline': {'version': BASE, 'commit': BASE_COMMIT, 'edgeTree': BASE_EDGE_TREE, 'capabilities': len(old_caps), 'relations': len(old_edges),
                     'fingerprintSha256': BASE_FINGERPRINT_SHA, 'edgeFilesSha256': BASE_EDGES_SHA},
        'candidate': {'version': manifest['version'], 'releaseStatus': '开发候选', 'capabilities': len(caps),
                      'relations': len(new), 'inputFilesSha256': files_digest(atlas, files + [atlas / 'manifest.json', atlas / 'relations.jsonl'])},
        'summary': summary, 'capabilities': capabilities, 'relations': relations,
    }


def serialize(report):
    # Keep individual changes on separate lines so downstream reviewers can diff them.
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    lines = ['{']
    for key in ('formatVersion', 'baseline', 'candidate', 'summary'):
        lines.append(f'  "{key}": {dump(report[key])},')
    for group in ('capabilities', 'relations'):
        lines.append(f'  "{group}": {{')
        fields = list(report[group].items())
        for position, (field, values) in enumerate(fields):
            comma = ',' if position < len(fields) - 1 else ''
            lines.append(f'    "{field}": [')
            lines.append(',\n'.join('      ' + dump(value) for value in values))
            lines.append('    ]' + comma)
        lines.append('  },' if group == 'capabilities' else '  }')
    return '\n'.join(lines + ['}', ''])


def update_summary(document, report):
    old, new = report['baseline'], report['candidate']
    cap, edge = report['summary']['capabilities'], report['summary']['relations']
    missing = report['summary']['withoutReplacement']
    stats = [
        '| 统计项 | 1.12 | 开发候选 |', '| --- | ---: | ---: |',
        f"| 全部能力编号（含弃用） | {old['capabilities']:,} | {new['capabilities']:,} |",
        f"| 有向前置关系 | {old['relations']:,} | {new['relations']:,} |", '',
        f"能力编号新增 {cap['added']:,}、移除 {cap['removed']:,}、可比字段修订 {cap['revised']:,}。"
        f"本轮新弃用 {cap['newlyDeprecated']:,}、恢复在用 {cap['reactivated']:,}。候选共有 "
        f"{cap['deprecatedInventory']:,} 个弃用编号，其中 {missing:,} 个无替代，其余 "
        f"{cap['deprecatedInventory'] - missing:,} 个指向在用编号。", '',
        f"有向关系新增 {edge['added']:,}、移除 {edge['removed']:,}、原边可比字段修订 {edge['revised']:,}。",
    ]
    begin, end = '<!-- generated:begin -->', '<!-- generated:end -->'
    if document.count(begin) != 1 or document.count(end) != 1:
        raise ValueError('候选说明缺少唯一的自动汇总区')
    before, block = document.split(begin)
    _, after = block.split(end)
    return '\n'.join([before + begin, *stats, end + after])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='核对已提交的候选差异是否与源数据一致')
    args = parser.parse_args()
    report = build(ROOT)
    notes = DEST / 'README.md'
    outputs = {DEST / 'changes.json': serialize(report),
               notes: update_summary(notes.read_text(encoding='utf-8'), report)}
    for path, content in outputs.items():
        if args.check:
            if not path.is_file() or content != path.read_text(encoding='utf-8'):
                parser.exit(1, f'{path.name} 与候选数据不符，请重新生成并审阅。\n')
        else:
            path.write_text(content, encoding='utf-8')
        print(path.relative_to(ROOT))


if __name__ == '__main__':
    main()
