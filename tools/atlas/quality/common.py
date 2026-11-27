"""质量流水线共用的读数据小工具。只读 atlas/，不写。"""
import glob
import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
ATLAS = os.path.join(ROOT, 'atlas')
QDIR = os.path.join(ATLAS, 'quality')


def rows(path):
    with open(path, encoding='utf-8') as fh:
        return [json.loads(l) for l in fh if l.strip()]


def load_caps(include_deprecated=False):
    caps = {}
    for f in sorted(glob.glob(os.path.join(ATLAS, 'capabilities', '*.jsonl'))):
        for c in rows(f):
            if include_deprecated or not c['status'].get('deprecated'):
                caps[c['id']] = c
    return caps


def load_relations():
    return rows(os.path.join(ATLAS, 'relations.jsonl'))


def stage(grades):
    """按起始年级归学段：1-6 小学，7-9 初中，10-12 高中。"""
    g = grades['from']
    return '小学' if g <= 6 else ('初中' if g <= 9 else '高中')


def grade_text(grades):
    f, t = grades['from'], grades['to']
    name = lambda g: ('高%s' % '一二三'[g - 10]) if g >= 10 else ('%d 年级' % g)
    return name(f) if f == t else '%s 至 %s' % (name(f), name(t))


def cap_brief(c):
    """给人和模型看的能力点精简版（不含任何生成理由）。"""
    st, a = c.get('standard') or {}, c.get('assess') or {}
    return {
        'id': c['id'], 'statement': c['statement'], 'subject': c['subject'],
        'grades': c['grades'], 'gradeText': grade_text(c['grades']), 'kind': c.get('kind'),
        'standard': {'doc': st.get('doc'), 'page': st.get('page'), 'stage': st.get('stage'),
                     'text': st.get('text'), 'literacy': st.get('literacy') or []},
        'assess': {'evidence': a.get('evidence') or [], 'prompt': a.get('prompt')},
    }
