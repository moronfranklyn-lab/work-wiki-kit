#!/usr/bin/env python3
# 用法：python3 04-方法与复盘/scripts/wiki体检.py
# 只读检查，不写任何库内正文；报告打印到 stdout，可重定向存档。
import os, re, sys, collections, datetime
import json, shutil, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# —— 台账（飞书 Base）检查参数 ——
BASE_TOKEN = 'SLppbkKWuauaopsThSlcYCSDn4b'
LEDGER_TABLE = 'tbl7W1OUQ6MXf5ju'
# 这三列任一为空，就等于事后看不出"谁做的、哪类事、成没成"
LEDGER_REQUIRED = ['执行AI', '事件类型', '结果']
SKIP = {'素材', '智选开发文档', '智选应用', '快照', 'doc-fetch-resources', '附件', '.obsidian', '.git'}
INDEX = '00-首页/索引.md'
LINK = re.compile(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]')
FENCE = re.compile(r'```.*?```', re.S)
CODESPAN = re.compile(r'`[^`\n]*`')
# 可作为"母页"的页名特征：目录说明、导航、索引、总览之类
PARENT_HINT = ('说明', '导航', '索引', '入口', '总览', '概览', '地图', '目录', 'README')


def strip_code(text):
    """去掉代码块与行内反引号，避免把示例里的 [[文件名]] 当成真链。"""
    return CODESPAN.sub('', FENCE.sub('', text))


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
    target = target.strip()
    cand = target + '.md'
    if cand in known:
        return cand
    base = os.path.basename(target)
    hits = [p for p in known if os.path.basename(p)[:-3] == base]
    return hits[0] if len(hits) == 1 else None


def ledger_check(limit=200):
    """读飞书台账，找必填列留空的记录。只读不写，自动翻页，不受单次 200 条上限影响。"""
    exe = shutil.which('lark-cli')
    if not exe:
        return '未找到 lark-cli，本项跳过', []
    fields, rows, offset, has_more, pages = None, [], 0, True, 0
    while has_more and pages < 20:
        cmd = [exe, 'base', '+record-list', '--base-token', BASE_TOKEN,
               '--table-id', LEDGER_TABLE, '--as', 'user', '--format', 'json',
               '--limit', str(limit), '--offset', str(offset)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except Exception as e:
            return f'调用失败（{e}），本项跳过', []
        if proc.returncode != 0:
            return f'lark-cli 返回非 0（{proc.stderr.strip()[:80]}），本项跳过', []
        try:
            data = json.loads(proc.stdout)['data']
        except Exception:
            return '返回解析失败，本项跳过', []
        fields = fields or data.get('fields', [])
        got = data.get('data', [])
        rows.extend(got)
        has_more = bool(data.get('has_more'))
        pages += 1
        if not got:            # 分页到底
            break
        offset += len(got)

    idx = {n: fields.index(n) for n in LEDGER_REQUIRED if n in fields}
    if len(idx) < len(LEDGER_REQUIRED):
        return '台账缺列，无法判定完整度', []
    no_i = fields.index('变更编号') if '变更编号' in fields else None
    bad = []
    for r in rows:
        blanks = [n for n in LEDGER_REQUIRED if r[idx[n]] in (None, '', [])]
        if blanks:
            no = r[no_i] if no_i is not None else '（无编号）'
            bad.append(f'{no}　缺：{"、".join(blanks)}')
    note = f'扫描 {len(rows)} 条（分 {pages} 页读全），字段齐全 {len(rows)-len(bad)} 条'
    if has_more:
        note += '；注意：翻页达上限仍未读完，只覆盖前 %d 条' % len(rows)
    return note, sorted(bad)


def main():
    docs = pages()
    known = set(docs)
    inbound = collections.defaultdict(set)   # 被引页 -> 引用它的页（不含索引）
    broken = []
    for p, t in docs.items():
        for m in LINK.finditer(strip_code(t)):
            r = resolve(m.group(1), known)
            if r is None:
                broken.append((p, m.group(1)))
            elif r != p and p != INDEX:
                inbound[r].add(p)

    idx = strip_code(docs.get(INDEX, ''))
    idx_targets = {resolve(m.group(1), known) for m in LINK.finditer(idx)}
    idx_targets.discard(None)
    missing_in_index = sorted(known - idx_targets - {INDEX})
    dead_in_index = sorted({m.group(1) for m in LINK.finditer(idx)
                            if resolve(m.group(1), known) is None})
    no_header = sorted(p for p, t in docs.items() if '> 摘要：' not in t[:600])
    orphans = sorted(p for p in known if not inbound[p] and p != INDEX)
    # 孤页分两类：同目录（或上级目录）里有"母页"可挂的，和确实无处可挂的
    live = {p for p in known if inbound[p]} | idx_targets   # 已连通或被索引挂过，都算母页
    def parent_of(o):
        o_dir = os.path.dirname(o)
        tops = [o_dir]
        if o_dir.count('/') >= 1:                     # 只在子目录里向上一级，不到库根
            tops.append(os.path.dirname(o_dir))
        for d in tops:
            cands = [p for p in known if os.path.dirname(p) == d and p in live
                     and p not in (o, INDEX)          # 不挂自己，索引不当母页
                     and any(h in os.path.basename(p) for h in PARENT_HINT)]
            if cands:
                return sorted(cands, key=len)[0]
        return None
    attachable = [(o, parent_of(o)) for o in orphans if parent_of(o)]
    no_home = [o for o in orphans if not parent_of(o)]
    outdated = {p for p, t in docs.items() if '> 状态：已过时' in t[:600]}
    stale_cited = sorted(p for p in outdated
                         if any(src not in outdated for src in inbound[p]))

    today = datetime.date.today().isoformat()
    print(f'# Wiki 体检报告（{today}）\n')
    print(f'入图范围 {len(docs)} 篇。本报告只读，未修改任何文件。\n')
    rows = [
        ('1 索引断链', dead_in_index),
        ('2 文件在、索引缺', missing_in_index),
        ('3 图谱连通：无入向链接的孤页（不含索引）', orphans),
        ('4 缺页头三行', no_header),
        ('5 已过时仍被现行页引用', stale_cited),
        ('6 全库双链解析失败', sorted({f'{p} -> {t}' for p, t in broken})),
    ]
    for name, items in rows:
        print(f'\n## {name}：{len(items)}\n')
        for it in items[:40]:
            print(f'- {it}')
        if len(items) > 40:
            print(f'- ……另有 {len(items)-40} 条')

    print('\n> 这一项衡量的是**关系图谱连通度**，不是待办清单。'
          '孤页不等于内容有问题，只说明它没连到母页。')
    print(f'\n### 3a 有母页可归：{len(attachable)}（补一条归属链即可）\n')
    for o, par in attachable[:40]:
        print(f'- {o}  →  可挂 `{par[:-3]}`')
    if len(attachable) > 40:
        print(f'- ……另有 {len(attachable)-40} 条')
    print(f'\n### 3b 暂无处可归：{len(no_home)}（等有母页再挂，不必硬补）\n')
    for o in no_home[:40]:
        print(f'- {o}')
    if len(no_home) > 40:
        print(f'- ……另有 {len(no_home)-40} 条')

    note, bad_ledger = ledger_check()
    print(f'\n## 7 台账记录不完整（缺执行AI／事件类型／结果）：{len(bad_ledger)}\n')
    print(f'> {note}\n')
    for it in bad_ledger[:40]:
        print(f'- {it}')
    if len(bad_ledger) > 40:
        print(f'- ……另有 {len(bad_ledger)-40} 条')
    print('\n> 判定标准：这三列任一为空，事后就看不出「谁做的、哪类事、成没成」。'
          '新记录请走 `04-方法与复盘/scripts/wiki收尾.py`，它缺字段会直接拒绝输出。')

    print('\n## 事实矛盾\n\n自动检查不做判断，由三九指定两页后人工比对。')


if __name__ == '__main__':
    main()
