#!/usr/bin/env python3
"""Wiki 体检（可选工具）。

用法：python3 scripts/wiki体检.py
只读，不修改任何文件。不会跑 Python 的话，直接对 AI 说「体检」，让它按
AGENTS.md 里的六项用自然语言检查即可，效果一样。
"""
import os
import re
import collections
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {'素材', '快照', '附件', '.obsidian', '.git', 'node_modules', '_归档', '90-工具缓存'}
INDEX = '00-首页/索引.md'
LINK = re.compile(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]')


def pages():
    out = {}
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            if f.endswith('.md') and not f.startswith('draft_'):
                p = os.path.relpath(os.path.join(root, f), ROOT)
                try:
                    out[p] = open(os.path.join(root, f), encoding='utf-8').read()
                except Exception:
                    pass
    return out


def resolve(target, known):
    cand = target.strip() + '.md'
    if cand in known:
        return cand
    base = os.path.basename(target.strip())
    hits = [p for p in known if os.path.basename(p)[:-3] == base]
    return hits[0] if len(hits) == 1 else None


def main():
    docs = pages()
    known = set(docs)
    inbound = collections.defaultdict(set)
    broken = []
    for p, t in docs.items():
        for m in LINK.finditer(t):
            r = resolve(m.group(1), known)
            if r is None:
                broken.append((p, m.group(1)))
            elif r != p and p != INDEX:
                inbound[r].add(p)

    idx = docs.get(INDEX, '')
    idx_targets = {resolve(m.group(1), known) for m in LINK.finditer(idx)}
    idx_targets.discard(None)
    rows = [
        ('1 索引断链', sorted({m.group(1) for m in LINK.finditer(idx)
                             if resolve(m.group(1), known) is None})),
        ('2 文件在、索引缺', sorted(known - idx_targets - {INDEX})),
        ('3 无正文入向链接的孤页（不含索引）',
         sorted(p for p in known if not inbound[p] and p != INDEX)),
        ('4 缺页头三行', sorted(p for p, t in docs.items() if '> 摘要：' not in t[:600])),
        ('5 已过时仍被现行页引用', []),
        ('6 全库双链解析失败', sorted({f'{p} -> {t}' for p, t in broken})),
    ]
    outdated = {p for p, t in docs.items() if '> 状态：已过时' in t[:600]}
    rows[4] = ('5 已过时仍被现行页引用',
               sorted(p for p in outdated if any(s not in outdated for s in inbound[p])))

    print(f'# Wiki 体检报告（{datetime.date.today().isoformat()}）\n')
    print(f'共 {len(docs)} 篇。只读检查，未修改任何文件。\n')
    for name, items in rows:
        print(f'\n## {name}：{len(items)}\n')
        for it in items[:40]:
            print(f'- {it}')
        if len(items) > 40:
            print(f'- ……另有 {len(items) - 40} 条')
    print('\n## 事实矛盾\n\n不自动判断，由人指定两页后比对。')


if __name__ == '__main__':
    main()
