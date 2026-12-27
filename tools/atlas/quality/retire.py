#!/usr/bin/env python3
"""弃用一批能力点，并把所有引用迁到接替的那一条。编号永不删除，只标弃用。

用法：python3 tools/atlas/quality/retire.py 清单.json [--write] [--date 2026-12-27]
清单是 [{"id","replacedBy"(可为空),"reason"}]。不加 --write 只报会改多少，不落盘。
已弃用能力点自己名下的题、样例、英文留作存档，不删。
"""
import collections, glob, json, os, sys
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../..'))
WRITE = '--write' in sys.argv
DATE = sys.argv[sys.argv.index('--date') + 1] if '--date' in sys.argv else ''
if WRITE and not DATE: sys.exit('落盘要写明日期：--date 2026-12-27')
todo = json.load(open(sys.argv[1]))
n = collections.Counter(); note = []

def rd(f): return [json.loads(l) for l in open(f, encoding='utf-8') if l.strip()]
def dump(f, rows, old):
    """只重写改过的行，没改的行一个字节都不动。"""
    if WRITE: open(f, 'w', encoding='utf-8').write(''.join((o if r is None else json.dumps(r, ensure_ascii=False)) + '\n' for r, o in zip(rows, old) if r != 'DROP'))
def lines(f): return [l.rstrip('\n') for l in open(f, encoding='utf-8') if l.strip()]

caps = {}
for f in sorted(glob.glob('atlas/capabilities/*.jsonl')):
    for c in rd(f): caps[c['id']] = c
todo = [t for t in todo if not caps[t['id']]['status']['deprecated']]
to = {t['id']: t['replacedBy'] for t in todo}
for a, b in to.items():
    if b and (b in to or caps[b]['status']['deprecated']): sys.exit(f'接替的那一条自己也弃用了：{a} → {b}')
mv = lambda i: to.get(i, i)

# 能力点
for f in sorted(glob.glob('atlas/capabilities/*.jsonl')):
    old, out = lines(f), []
    for l in old:
        c = json.loads(l)
        if c['id'] in to:
            c['status'].update(deprecated=True, replacedBy=to[c['id']]); out.append(c); n['弃用'] += 1
        else: out.append(None)
    dump(f, out, old)

# 先后关系：改指，去掉自指、重复、反向、成环的
f = 'atlas/relations.jsonl'; old = lines(f); E = [json.loads(l) for l in old]
keep = {(e['from'], e['to']) for e in E if e['from'] not in to and e['to'] not in to}
nxt = collections.defaultdict(set)
for a, b in keep: nxt[a].add(b)
def reach(a, b):
    seen, st = {a}, [a]
    while st:
        x = st.pop()
        if x == b: return True
        for y in nxt[x] - seen: seen.add(y); st.append(y)
    return False
out = []
for e in E:
    a, b = e['from'], e['to']
    if a not in to and b not in to: out.append(None); continue
    x, y = mv(a), mv(b)
    why = '接替为空' if not (x and y) else '自指' if x == y else '已有同一条' if (x, y) in keep else '会成环' if reach(y, x) else ''
    if why: out.append('DROP'); n['先后·去掉·' + why] += 1; note.append(('先后', why, a, b, x, y))
    else: out.append({**e, 'from': x, 'to': y}); keep.add((x, y)); nxt[x].add(y); n['先后·改指'] += 1
dump(f, out, old)

# 同主题相关
ends = {frozenset(p) for p in keep}
f = 'atlas/related.jsonl'; old = lines(f); R = [json.loads(l) for l in old]
have = {frozenset((r['a'], r['b'])) for r in R if r['a'] not in to and r['b'] not in to} | {frozenset(p) for p in keep}
out = []
for r in R:
    if r['a'] not in to and r['b'] not in to:  # 改指后已经有先后关系的，不再重复记相关
        dup = frozenset((r['a'], r['b'])) in ends; n['相关·去掉'] += dup; out.append('DROP' if dup else None); continue
    x, y = mv(r['a']), mv(r['b'])
    if not (x and y) or x == y or frozenset((x, y)) in have: out.append('DROP'); n['相关·去掉'] += 1
    else: out.append({**r, 'a': x, 'b': y}); have.add(frozenset((x, y))); n['相关·改指'] += 1
dump(f, out, old)

# 课时、教材章节
f = 'atlas/mappings/lesson-capabilities.jsonl'; old = lines(f); out = []
for l in old:
    r = json.loads(l)
    if not any(c['id'] in to for c in r['caps']): out.append(None); continue
    got = {}
    for c in r['caps']:
        i = mv(c['id'])
        if not i: continue
        if i in got: got[i]['fit'] = 'main' if 'main' in (got[i]['fit'], c['fit']) else got[i]['fit']
        else: got[i] = {**c, 'id': i}
    r['caps'] = sorted(got.values(), key=lambda c: c['fit'] != 'main'); n['课时'] += 1
    if not r['caps']: note.append(('课时空了', r['lesson']))
    out.append(r)
dump(f, out, old)
f = 'atlas/mappings/textbook-chapters.jsonl'; old = lines(f); out = []
for l in old:
    r = json.loads(l)
    if not any(c['id'] in to for c in r['capabilities']): out.append(None); continue
    got = {}
    for c in r['capabilities']:
        i = mv(c['id'])
        if i and i not in got: got[i] = {**c, 'id': i, 'statement': caps[i]['statement']}
    r['capabilities'] = list(got.values()); n['教材章节'] += 1; out.append(r)
dump(f, out, old)

# 别的能力点的题里，错项指向的前置
def ptr(o, owner):
    ch = 0
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ('prereq', 'target') and v in to:
                o[k] = None if to[v] in (None, owner) else to[v]; ch += 1
            else: ch += ptr(v, owner)
    elif isinstance(o, list): ch = sum(ptr(v, owner) for v in o)
    return ch
for f in ('atlas/companion/diagnostics.jsonl', 'atlas/companion/diagnostics-2.jsonl', 'atlas/companion/diag-blind.jsonl', 'atlas/companion/probes.jsonl'):
    old, out = lines(f), []
    for l in old:
        r = json.loads(l); c = 0 if r['id'] in to else ptr(r, r['id'])
        n['错项前置·' + os.path.basename(f)] += c; out.append(r if c else None)
    dump(f, out, old)

# 教材对照的底稿：整段字符串替换
for f in glob.glob('tools/atlas/textbook/review*.json') + ['tools/atlas/textbook/map_chapters.py', 'tests/companion/examples.json']:
    t = s = open(f, encoding='utf-8').read()
    for a, b in to.items():
        if a in t and b: n['底稿·' + os.path.basename(f)] += t.count(a); t = t.replace(a, b)
        elif a in t: note.append(('底稿里还有无接替的', f, a))
    if WRITE and t != s: open(f, 'w', encoding='utf-8').write(t)

if WRITE:
    with open('atlas/quality/capability-fixes.jsonl', 'a', encoding='utf-8') as o:
        for t in todo: o.write(json.dumps({'id': t['id'], 'date': DATE, 'change': '弃用', 'before': None, 'after': t['replacedBy'], 'why': t['reason']}, ensure_ascii=False) + '\n')
print('落盘' if WRITE else '空跑', dict(n))
for x in note: print('  ', *x)
