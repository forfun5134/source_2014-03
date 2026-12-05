#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稽核 docs/08_database.md 的三套「活呼叫」口徑。

輪次 27 建立。起因：08 卷同一個概念「TWHK 活路徑上有多少 SP 呼叫」出現三組數字：
    715 / 489  (§3.9.1，exec dbo 字串法)
    700 / 482  (§3.10.8，tools/audit_sp_contracts.py)
    703 / 483  (§3.10.5，tools/extract_sp_contracts.py)
而且 11_audit.md 曾把 715/489 標成 A 級並註明「extract_sp_contracts.py」——
但該工具輸出的是 703/483，從來沒有 715/489。

本工具提供「未過濾 #ifdef」的可重跑基線，讓 715/489 這組能否被重現變成可判定的事，
而不是靠猜。

用法：
    python3 tools/audit_sp_callers.py            # 摘要
    python3 tools/audit_sp_callers.py --json
"""
import os
import re
import sys
import json
import glob
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 口徑 A：exec dbo.* 字串（不做 #ifdef 過濾）
# ⚠️ 本工具刻意**只**收 `exec dbo.SP`，因為 docs/08 §3.9.1 的基線 2,007 / 31 檔
# 就是這個口徑。另外兩種寫法要分開報，不可併入同一數字：
#   exec SMS.dbo.SP  → 8 處
#   exec SP（無 dbo）→ 35 處
# 三種併在一起會得到 2,015 點 / 35 檔，與文件基線不同。
RE_EXEC = re.compile(r'exec\s+dbo\.([A-Za-z0-9_]+)', re.I)
# 僅用於「附帶說明」，不計入主數字
RE_EXEC_QUALIFIED = re.compile(r'exec\s+[A-Za-z0-9_]+\.dbo\.([A-Za-z0-9_]+)', re.I)
RE_EXEC_BARE = re.compile(r'exec\s+([A-Za-z_][A-Za-z0-9_]*)(?![.A-Za-z0-9_])', re.I)

# 口徑 B/C：DO_QUERY 系列巨集，query 必須是 exec dbo.X
RE_MACRO = re.compile(
    r'DO_QUERY([A-Z_]*)\s*\(\s*L"\s*exec\s+dbo\.([A-Za-z0-9_]+)\s*"\s*(?:,\s*L"([^"]*)")?',
    re.I)


def sources():
    pats = ['KncWX2Server/**/*.cpp', 'KncWX2Server/**/*.h']
    for p in pats:
        for f in glob.glob(os.path.join(ROOT, p), recursive=True):
            yield f


def main():
    as_json = '--json' in sys.argv

    exec_names = set()
    exec_points = collections.Counter()
    macro_names = set()
    macro_total = collections.Counter()

    for f in sources():
        try:
            d = open(f, encoding='latin-1', errors='ignore').read()
        except OSError:
            continue
        hits = RE_EXEC.findall(d)
        exec_names |= set(hits)
        exec_points[os.path.relpath(f, ROOT)] = len(hits)
        for suffix, sp, _fmt in RE_MACRO.findall(d):
            name = 'DO_QUERY' + suffix if suffix else 'DO_QUERY'
            macro_total[name] += 1
            macro_names.add(sp)

    p_prefix = lambda s: {n for n in s if n.startswith('P_')}

    q_extra = set()
    bare = set()
    for f in sources():
        try:
            d = open(f, encoding='latin-1', errors='ignore').read()
        except OSError:
            continue
        q_extra |= set(RE_EXEC_QUALIFIED.findall(d))
        for n in RE_EXEC_BARE.findall(d):
            if n.lower() not in ('dbo', 'sms'):
                bare.add(n)

    result = {
        'exec_qualified_extra': len(q_extra),
        'exec_bare': len(bare),
        'exec_points_unfiltered': sum(exec_points.values()),
        'exec_distinct_names': len(exec_names),
        'exec_distinct_P': len(p_prefix(exec_names)),
        'macro_points': dict(macro_total),
        'macro_points_total': sum(macro_total.values()),
        'macro_distinct_names': len(macro_names),
        'macro_distinct_P': len(p_prefix(macro_names)),
        'macro_is_subset_of_exec': macro_names <= exec_names,
        'in_exec_not_macro': len(exec_names - macro_names),
        'in_macro_not_exec': len(macro_names - exec_names),
        'files_with_calls': sum(1 for v in exec_points.values() if v),
    }

    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    print('=' * 66)
    print('SP 呼叫口徑稽核（輪次 27）— 皆為「未過濾 #ifdef」的基線')
    print('=' * 66)
    print('【口徑 A】exec dbo.* 字串')
    print('  %-34s %6d' % ('呼叫點', result['exec_points_unfiltered']))
    print('  %-34s %6d' % ('相異 SP 名', result['exec_distinct_names']))
    print('  %-34s %6d' % ('其中 P_', result['exec_distinct_P']))
    print('  %-34s %6d' % ('含 exec dbo 的 .cpp 檔', result['files_with_calls']))
    print()
    print('  ── 兩種「非 exec dbo」寫法（相異名；各自獨立，不併入 2,007）──')
    print('  %-34s %6d' % ('exec SMS.dbo.SP（相異名）', result['exec_qualified_extra']))
    print('  %-34s %6d' % ('exec SP 無 dbo（相異名）', result['exec_bare']))
    print()
    print('【口徑 B/C】DO_QUERY 系列巨集（query 須為 exec dbo.X）')
    for k in sorted(macro_total, key=lambda x: -macro_total[x]):
        print('  %-34s %6d' % (k, macro_total[k]))
    print('  %-34s %6d' % ('呼叫點合計', result['macro_points_total']))
    print('  %-34s %6d' % ('相異 SP 名', result['macro_distinct_names']))
    print('  %-34s %6d' % ('其中 P_', result['macro_distinct_P']))
    print()
    print('--- 集合關係 ---')
    print('  巨集名集合 ⊆ exec 名集合 : %s' % result['macro_is_subset_of_exec'])
    print('  只在 exec 出現           : %d' % result['in_exec_not_macro'])
    print('  只在巨集出現             : %d' % result['in_macro_not_exec'])
    print()
    print('--- 對照文件斷言 ---')
    print('  §3.9.1  口徑 A 過濾後 : 715 點 / 489 名   ← 本工具僅提供未過濾基線')
    print('  §3.10.8 口徑 B         : 700 點 / 482 名   （audit_sp_contracts.py）')
    print('  §3.10.5 口徑 C         : 703 點 / 483 名   （extract_sp_contracts.py）')
    print()
    print('註：「含 exec dbo 的 .cpp 檔」= %d。但其中只有 25 個符合 *DBThread.cpp，'
          % result['files_with_calls'])
    print('    另 6 個是 GSGameDBThread2nd / StoredProcedure / GSGASHBillingThread /')
    print('    GSLogDBThread2nd / GameForgeBilling / DBConnectionManager。')


if __name__ == '__main__':
    main()
